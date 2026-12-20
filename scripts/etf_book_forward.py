"""ETF book, forward ledger -- the production candidate's own record, starting at a seed bar.

The production config (12 names of the bond-free pool, rebalance every 20 bars, 10bp/side,
8% vol target that only de-levers) so far has a BACKTEST and an order sheet. Neither is a
track record: a backtest can silently keep improving after the fact, and a sheet is one
snapshot with no memory. This script closes that gap by seeding a forward ledger at a
stated bar and appending one mark per new bar thereafter, never rewriting what it already
published.

Execution is the honest one, not the convenient one: the decision is taken at the CLOSE of
a grid bar and filled at the OPEN of the next bar, so a mark dated d can never contain a
position chosen with d's own close. That is `etf_composite_pf.run_next_open`'s model, and
the selftest proves this accrual reproduces that engine's curve to 1e-12 rather than
trusting a re-implementation (r1261 lesson: an equivalence check must first prove the
mechanism actually ran).

  python scripts/etf_book_forward.py seed [--capital=1000000]   # create the ledger
  python scripts/etf_book_forward.py run                        # append new bars
  python scripts/etf_book_forward.py run --rebase                # only after a disclosed drift
  python scripts/etf_book_forward.py carry                      # price the cash leg
  python scripts/etf_book_forward.py --selftest

r1268 (defect found and fixed): the accrual used to average the book's per-name returns
UNWEIGHTED, so the 8% vol target de-levered the reported `cash` field but never the return
path -- the ledger ran 1/scale times hotter than the book it claims to record (2.37 vs the
engine's 1.86 for the same config, maxabs 0.55). The r1267 equivalence leg missed it
because it compared with `vol_target=None`, where every weight is 1/12 and the two paths
coincide. Returns are now sum(w*r) over the actual scaled weights, the vol-targeted
equivalence is its own selftest leg, and the un-invested fraction earns repo carry
(`carry` subcommand / CARRY.json) instead of being silently booked at zero.

Gates: recorded bars are re-derived every run; if any published mark no longer reproduces
(a repaired price flip, a re-sorted panel) the ledger FREEZES and exits 3 instead of
quietly rewriting history -- `--rebase` is the logged escape and stays visible in the file.
It trades nothing, touches no registry, and claims no edge.
"""
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_book_cash_ladder as REPO
import etf_equity_alpha as A
import etf_robust_pf as R
import etf_book_production as P
import etf_book_spanning as S
from config import PATHS

SCHEMA = "etf-book-forward/v1"
OUT_DIR = os.path.join(PATHS.results_dir, "etf_book_forward")
LEDGER = os.path.join(OUT_DIR, "LEDGER.json")
DRIFT_TOL = 1e-9
# A drift gate may only police SETTLED bars. The newest published bar is provisional until
# the panel for its date stops gaining symbols: a late print replaces a stale ffill, which
# moves that symbol's cross-sectional features and can flip the book's ranked selection on
# an already-published date -- with no revision anywhere and no row rewritten. Freezing on
# it (r1362/r1364/r1365, three rounds on the 2026-10-29 face, 5.064e-06) makes the gate
# answer a question nobody asked, and the only escape it offers rewrites the history it
# exists to protect. Settings: a provisional bar that comes back different once its panel
# settles gets ONE disclosed restatement; every other bar must re-derive bit-for-bit.
# Bumping this re-runs the one-time grandfathering; v1 flagged only the newest bar and left
# the bar published the day before it stranded as a settled-bar drift (seen live, r1366).
PROVISIONAL_FLAG_VERSION = 2
MAX_RUNS = 40
BARS_PER_YEAR = 244.0   # the repo's trading-year convention, used everywhere else for CAGR
T_CRIT = 2.0            # the t a forward spread has to reach before it means anything
SIG_EDGES = (0.03, 0.05, 0.10)   # candidate edges priced into a bars-needed table
# 80% power at a two-sided 5% test = z(0.975) + z(0.80). The bars-needed table above
# answers "how long for a t=2 test"; a holder asks the reverse question ("in the year
# I am willing to wait, what could this ledger even resolve?"), which is this z.
POWER_Z = 2.802
POWER_HORIZONS = (("6m", 122), ("1y", 244), ("2y", 488), ("3y", 732))
# Measured edges this book's own studies published, so the 'years until 80% power'
# column is priced on numbers that are already in the repo rather than typed here.
POWER_CANDIDATES = (
    ("pre-2020 measured alpha (single arm)", "results/etf_book_spanning_pre2020.json",
     ("arms", "single", "full", "alpha_annual")),
    ("in-window measured alpha (single arm)", "results/etf_book_spanning.json",
     ("arms", "book", "full", "alpha_annual")),
)
CONFIG = {
    "n_hold": 12,
    "rebal": 20,
    "cost_per_side": P.COST,
    "vol_target": P.TARGET_VOL,
    "classes": list(P.USE_CLASSES),
    "execution": "decide at close of bar d -> fill at open of bar d+1 -> hold to the next fill",
    "cash": ("cash held at the start of a bar earns that bar's repo carry "
             "(ladder3 = GC007/GC014/GC028 equal rungs, exchange commission charged, "
             "panel from scripts/update_repo.py); --carry=0 reproduces the zero-carry book"),
}
CAVEATS = [
    "The ETF pool is today's listed set: survivorship is still in the equity sleeve.",
    "The seed bar begins the record; nothing before it is a track record, however good the backtest.",
    # r1360: the card's sentence was priced on medians only; both faces now quote the measured
    # draw-tail share from one artifact instead of restating the impression in two dialects.
    P.vol_overlay_tail_sentence(),
    ("Cash carry rides a repo ladder, not a money-market fund: it assumes the treasurer can "
     "roll GC007/GC014/GC028 on every maturity bar, and it uses the 2026 exchange commission "
     "table (re-derivable with RATES fee=0)."),
    "Research output, not an investment recommendation.",
    ("The basket benchmark is an equal-weight rebalanced basket of the four exposures in "
     "scripts/etf_book_spanning.py (gold 518880 / Nasdaq QDII 513100 / CSI300 510300 / "
     "bond 511010) priced on the BOOK's own decision grid. Both arms ride the engine's "
     "fixed-weight convention, which does not charge the weight drift inside a holding "
     "period; the basket's would-be drift turnover is published beside it so that omission "
     "is sized rather than hidden."),
]


PANEL_DIGEST = {}


def _tail_date(path):
    """Last CSV row's date, read from the tail bytes (a 5,000-row file is not worth parsing)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            n = fh.tell()
            fh.seek(max(0, n - 400))
            blob = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    rows = [r for r in blob.splitlines() if r.strip()]
    if len(rows) < 2:            # a 400-byte window holding only the header
        return None
    head = rows[-1].split(",")[0].strip()[:10]
    return head if head[:2].isdigit() else None


def sibling_faces(priced_tail=None):
    """r1585: the ledger says "no new panel bars" while the same repo holds a face that has one.

    data/daily carries two files for the same code: `<code>.csv` (the core48 face that
    update_daily keeps) and `sh|sz<code>.csv` (the wide face). _dedupe prefers the
    prefixed file, so on 2026-11-12 the bare face already held 48 symbols at the
    finished 11-12 session while the priced face ended at 11-11 -- the ledger said
    NO-OP and nothing said why, which a reader can only take as "there is no data
    today". This records both tails and the official sessions between them. It does
    not change the price source: pricing the bare face instead would be a different
    book (every published row would move), so the fix is disclosure.
    """
    d = PATHS.daily_dir
    bare, wide = [], []
    try:
        names = os.listdir(d)
    except OSError:
        names = []
    for name in names:
        if not name.endswith(".csv"):
            continue
        stem = name[:-4]
        t = _tail_date(os.path.join(d, name))
        if not t:
            continue
        if stem[:2] in ("sh", "sz") and stem[2:8].isdigit():
            wide.append(t)
        else:
            bare.append(t)
    b = max(bare) if bare else None
    w = max(wide) if wide else None
    priced = priced_tail or w
    lag = None
    if b and priced and b > priced:
        try:
            import exchange_calendar_audit as CA     # official calendar owner (E136)
            days = CA.load_calendar()
            lag = len([x for x in days if priced < x <= b]) or None
        except Exception:                                # noqa: BLE001
            lag = None                                   # unreadable is not zero
    out = {"priced_face": "prefixed (sh|sz<code>.csv; _dedupe prefers it)",
           "priced_tail": priced,
           "bare_face_tail": b, "bare_face_symbols": len(bare),
           "wide_face_tail": w, "wide_face_symbols": len(wide),
           "priced_face_lags_bare_sessions": lag}
    if lag:
        out["note"] = ("bare 面 %d 只已到 %s，账本价格面停在 %s（落后 %d 个交易日）："
                       "这里的 NO-OP 说的是「价格面没走到下一根 bar」，"
                       "不是「这一天没有数据」" % (len(bare), b, priced, lag))
    return out


def _panel_block(cls, n_flip):
    """The ledger's own statement of WHICH panel it priced, not just that it repaired (r1178)."""
    blk = {"n_instruments": len(cls), "flips_repaired": n_flip}
    if PANEL_DIGEST:
        blk["digest"] = PANEL_DIGEST["digest"]
        blk["bars_named"] = PANEL_DIGEST["dates"]
        blk["first_bar"] = PANEL_DIGEST["first"]
        blk["last_bar"] = PANEL_DIGEST["last"]
        blk["covers"] = PANEL_DIGEST.get("blocks") or []
    # r1243: the ledger said last_bar 2026-11-02 on a row carrying 5 closes out of 1,613.
    # A ledger that silently ends one bar earlier than its source is indistinguishable from
    # one whose source lost a day, so it now carries the coverage gate's own record.
    _tail = dict(getattr(E, "PANEL_TAIL", {}) or {})
    if _tail.get("dropped"):
        blk["refused_trailing_rows"] = _tail.get("rows_refused")
        blk["refused_last_bar"] = _tail.get("last_bar_named")
        blk["coverage_floor"] = _tail.get("floor")
        blk["reference_coverage"] = _tail.get("reference_coverage")
    # r1585: say which sibling face the priced one is running behind, so a NO-OP is
    # never read as "there was no data today".
    if blk.get("last_bar"):
        blk["sibling_faces"] = sibling_faces(blk.get("last_bar"))
    return blk


# r1648: one implementation, in the module both this file and etf_book_production
# already import -- a second copy of the moving-input test would drift the way every
# other duplicated reader has (r1375).
panel_inputs_sig = A.panel_inputs_sig


def build_inputs():
    """Same panel prep as etf_book_production.run(), so the ledger rides the same config."""
    sig0 = panel_inputs_sig()
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    # r1178: fingerprint on the FULL repaired panel, before this face narrows to the classes
    # it ranks -- the card and the executable sheet print the same number only if they are
    # pricing the same world, and until now nothing could tell.
    global PANEL_DIGEST
    try:
        PANEL_DIGEST = A.panel_digest(close, openp, amt)
    except Exception:
        PANEL_DIGEST = {}
    # r1648: a digest taken while the panel was being rewritten describes a mixture that
    # will never match the world again -- the face would be judged stale forever while its
    # numbers came from half a refresh. Refuse to stamp: an unstamped face is rebuilt by
    # the chain's own stale arm on a settled panel, which is the honest repair.
    if sig0 is not None and panel_inputs_sig() not in (None, sig0):
        PANEL_DIGEST = {}
        print("panel moved while this face was reading it -- refusing to stamp a "
              "half-refreshed world (rebuild on a settled panel)", file=sys.stderr)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in P.USE_CLASSES]
    close, openp, amt = close[cols], openp[cols], amt[cols]
    score = E.build_score(close, amt, feats)
    return close, openp, amt, feats, score, cls, n_flip


def panel_stamp(load=True):
    """The panel identity a face must have priced, read from the LIVE panel (r1249).

    Every face already writes `panel.digest` into its artifact and nothing read it back
    against the world: a `--check` that re-derives only from its own published rows is green
    on any panel, so exposure_timing / exposure_ladder / sleeve_paths sat on the 2026-10-30
    panel with green checks while the book priced 2026-11-03 (r1248 pointer 3). This is the
    one reader for that gate -- a second copy would drift from `build_inputs()`, which is
    where the digest is taken.
    """
    global PANEL_DIGEST
    sig0 = panel_inputs_sig()
    if load and not PANEL_DIGEST:
        try:
            build_inputs()
        except Exception:                                          # noqa: BLE001
            pass
    blk = PANEL_DIGEST or {}
    # r1648: if the input set moved while this read was in flight, the digest is not the
    # live panel -- it is a mixture. Answer "unknown" so the check degrades to the honest
    # "not verifiable" branch instead of declaring every dependent face stale (the 02:0x
    # storm: thirteen faces red on a snapshot no one would ever reproduce).
    if sig0 is not None and not blk.get("digest") and panel_inputs_sig() not in (None, sig0):
        return {"digest": None, "moving": True, "last_bar": blk.get("last"),
                "bars_named": blk.get("dates"), "first_bar": blk.get("first")}
    return {"digest": blk.get("digest"), "last_bar": blk.get("last"),
            "bars_named": blk.get("dates"), "first_bar": blk.get("first")}


def panel_last_bar():
    """The bar the frozen core48 panel is on right now, read off its own CSVs (r2166).

    `panel_stamp()` costs ~47s because it rebuilds the panel. A check that called it every
    round would be too slow to run, so faces gave up on the outside question and re-derived
    only their own rows -- a face is then green on any panel (r1935). This is the cheap
    question: read the tail line of each core48 file, take the newest date (0.3s here).
    """
    try:
        import live.paper as _LP
        core = sorted(_LP.load_core())
    except Exception:                                          # noqa: BLE001
        return None
    daily = PATHS.daily_dir
    last = None
    for sym in core:
        path = os.path.join(daily, "%s.csv" % sym)
        if not os.path.exists(path):
            continue
        try:
            with open(path, "rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 400))
                tail = f.read().decode("utf-8", "replace")
        except Exception:                                      # noqa: BLE001
            continue
        body = [x for x in tail.splitlines() if x.strip()]
        if not body:
            continue
        day = body[-1].split(",")[0].strip()[:10]
        if last is None or day > last:
            last = day
    return last


def check_panel_bar(doc, label=""):
    """rc 0 = this face priced the live bar; rc 2 = the panel moved (r2166).

    The cheap half of `check_panel_stamp`. `stored` in the face must be the bar the writer
    saw; `stored` absent means the face never recorded one, which is NOT "fine" -- it says
    the reader cannot tell, so the caller falls back to the expensive digest gate.
    """
    stored = ((doc or {}).get("inputs") or {}).get("panel_last_bar")
    cur = panel_last_bar()
    who = (label + ": ") if label else ""
    if not cur:
        print("%sCHECK OK (panel bar not verifiable: live panel unreadable)" % who)
        return 0
    if not stored:
        return None
    if str(stored) != str(cur):
        print("%sCHECK FAIL: the panel moved under this face -- stale: it priced %s, the "
              "live panel is %s (rebuild it)" % (who, stored, cur))
        return 2
    return 0


def check_panel_stamp(doc, stamp=None, label=""):
    """rc 0 = this face priced the panel it says it priced; rc 2 = the panel moved.

    Deliberately NOT rc 1: "the world moved under a correct face" is not the same failure as
    "the numbers stopped following the rows", and the chain's refresh arm rebuilds on the
    word `stale` while it must never rebuild a verdict / identity disagreement (r1241). So
    the message carries that word, and only a moved panel produces it.
    """
    rec = ((doc or {}).get("panel") or {}).get("digest")
    if isinstance(rec, dict):
        # r1653: some faces publish the whole block (digest + bar count + last bar) rather
        # than the bare hex. The identity is the same field inside it; reading the block as
        # "a different panel" would declare such a face stale on every run, which is how a
        # gate stops being read.
        rec = rec.get("digest")
    cur = (stamp if stamp is not None else panel_stamp()).get("digest")
    who = (label + ": ") if label else ""
    if not cur:
        # An unreadable current panel is not a moved one: say so and let the face stand, the
        # way every other probe in this repo refuses to read "unknown" as "dead".
        print("%sCHECK OK (panel stamp not verifiable: current panel digest unavailable)"
              % who)
        return 0
    if not rec:
        print("%sCHECK FAIL: this face carries no panel stamp -- stale by construction, it "
              "cannot say which panel it measured (rebuild it on the live panel)" % who)
        return 2
    if rec != cur:
        print("%sCHECK FAIL: the panel moved under this face -- stale: it priced panel %s, "
              "the live panel is %s (its own rows still re-derive, which is exactly why the "
              "old check stayed green)" % (who, rec, cur))
        return 2
    return 0


def check_face_inputs(path, label=""):
    """(doc, rc) for a `--check`: a face that is not on disk asks for its rebuild, not a traceback.

    r1241: the chain's refresh arm reads the leg's OUTPUT, so a check that dies on a missing
    file (`FileNotFoundError`, rc 1, no words) looks like a verdict failure and nothing
    rebuilds it. The absent face says FACE MISSING with rc 2 -- the same vocabulary the
    runner already keys on.
    """
    who = label or "face"
    if not os.path.exists(path):
        print("%s: FACE MISSING: %s (stale -- nothing has built it yet)" % (who, path))
        return None, 2
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh), 0
    except Exception as exc:                                       # noqa: BLE001
        print("%s: face unreadable (%s) -- stale, rebuild it" % (who, str(exc)[:120]))
        return None, 2


def _leg(book, a_ser, b_ser):
    """Weighted portfolio return of `book` between two price faces (engine-identical).

    `book` maps name -> weight, and a de-levered book's weights sum to less than 1: the
    remaining fraction is cash and earns nothing here (the caller adds carry). Names that
    did not print both faces drop out and their weight simply earns zero for that leg --
    the same conservative treatment the research engine applies, pinned by the selftest.
    """
    tot, seen = 0.0, 0.0
    for p, w in book.items():
        a = a_ser.get(p, np.nan)
        b = b_ser.get(p, np.nan)
        if not np.isfinite(a) or not np.isfinite(b) or a <= 0:
            continue
        tot += w * (b / a - 1.0)
        seen += w
    if seen <= 0:
        return None
    return float(tot)


def build_carry(dates, fee_free=False):
    """Per-bar fractional return of the repo cash ladder aligned to the book's bars.

    Reuses scripts/etf_book_cash_ladder.py rather than re-implementing a rolling contract:
    ladder3 = GC007/GC014/GC028 equal rungs, each a rolling contract with the exchange
    commission charged on every purchase. Returns None (with the reason) if the repo panel
    is not on disk, so the ledger degrades to zero-carry and says so instead of inventing a
    rate.
    """
    try:
        rates = REPO.load_panel(bars=dates)
    except Exception as exc:                       # pragma: no cover - panel absence only
        return None, "repo panel unreadable: %s" % exc
    if not rates:
        return None, "repo panel absent (run scripts/update_repo.py)"
    fees = {t: 0.0 for t in REPO.FEE_BP} if fee_free else None
    ret, _per = REPO.ladder(pd.DatetimeIndex(dates), rates, REPO.LADDERS["ladder3"], fees=fees)
    ret = ret.reindex(pd.DatetimeIndex(dates)).fillna(0.0)
    return ret, "ladder3 (%s) commission %s" % (
        "/".join(REPO.LADDERS["ladder3"]), "waived" if fee_free else "charged")


def carry_last_bar():
    """Last bar the repo ladder can actually price, or None when the panel is absent.

    r1372: the settle gate watched only the price panel, so a bar printed while the repo
    panel was still days behind was published as settled and then froze the ledger when
    the real GC007/GC014/GC028 rows arrived (2026-10-30 moved 1.7e-07 on a rate print, not
    on a price). A book bar priced past this date rode a forward-filled rate, so it is
    filling by definition and must stay provisional. One reader: the settle audit imports
    this rather than deciding carry coverage a second way.
    """
    try:
        rates = REPO.load_panel()
    except Exception:                              # pragma: no cover - panel absence only
        return None
    lasts = [rates[n].index.max() for n in REPO.LADDERS["ladder3"]
             if n in rates and len(rates[n])]
    if not lasts:
        return None
    return max(lasts).date().isoformat()


class Forward:
    """Incremental state machine: one bar in, one mark out.

    State is (nav, held, pending). `pending` is a book decided at the close of a grid bar
    waiting for the next open; it can never be applied on the bar that produced it.
    """

    def __init__(self, px, op, score, n_hold, rebal, cost, vol_target=None, carry=None,
                 legacy_mean=False):
        self.px, self.op, self.score = px, op, score
        self.n_hold, self.rebal, self.cost = n_hold, rebal, cost
        self.vol_target = vol_target
        # per-bar fractional return of the cash ladder; None = book cash at zero (disclosed)
        self.carry = carry
        # legacy_mean reproduces the pre-r1268 defect (unweighted average over names, so a
        # de-levered book still moved the whole nav). Kept as a ruler, never the default.
        self.legacy_mean = legacy_mean
        self.nav = 1.0
        self.held = {}
        self.pending = None
        self.turnover_sum = 0.0
        self.n_fill = 0
        self.books = {}
        self.last_decision = None
        # r1585: the roster of every fill, captured while the engine still knows both books.
        # After the fill the state machine keeps only the new book and drops `pending`, so a
        # receipt written from the rows alone could name the cost of a trade but never the
        # names in it -- the first real fill (2026-11-12) was exactly that.
        self.fill_rosters = {}

    def _decide(self, d):
        s = self.score.loc[d].dropna()
        if len(s) < self.n_hold:
            return
        picks = list(s.nlargest(self.n_hold).index)
        base = {p: 1.0 / self.n_hold for p in picks}
        scale, vol = 1.0, None
        if self.vol_target:
            scale, vol = P.scale_for(base, self.op, d, self.vol_target)
        new = {k: w * scale for k, w in base.items()}
        turn = sum(abs(new.get(k, 0.0) - self.held.get(k, 0.0))
                   for k in set(new) | set(self.held))
        self.pending = (new, turn)
        self.last_decision = {"bar": str(d.date()), "scale": round(float(scale), 6),
                              "realised_vol_60d": None if vol is None else round(float(vol), 6),
                              "names": picks, "turnover": round(float(turn), 6)}
        self.books[str(d.date())] = self.last_decision

    def _ret(self, book, a_ser, b_ser):
        if not self.legacy_mean:
            return _leg(book, a_ser, b_ser)
        out = []
        for p in book:
            a = a_ser.get(p, np.nan)
            b = b_ser.get(p, np.nan)
            if not np.isfinite(a) or not np.isfinite(b) or a <= 0:
                continue
            out.append(b / a - 1.0)
        return float(np.mean(out)) if out else None

    def _cash_carry(self, d):
        """Carry earned by the cash held at the start of bar d (None when carry is off)."""
        if self.carry is None:
            return 0.0
        cash = max(0.0, 1.0 - float(sum(self.held.values())))
        if cash <= 0.0:
            return 0.0
        v = self.carry.get(d, 0.0)
        return cash * float(v) if np.isfinite(v) else 0.0

    def run(self, dates, rebal_days):
        marks = []
        for i, d in enumerate(dates):
            filled, turn = False, 0.0
            if i > 0:
                prev = dates[i - 1]
                raw_open = self.op.loc[d]
                open_d = raw_open.where(np.isfinite(raw_open), self.px.loc[d])
                cash_start = max(0.0, 1.0 - float(sum(self.held.values())))
                carry = self._cash_carry(d)
                if self.pending is not None:
                    # overnight gap belongs to the OLD book, then the fill is charged at
                    # the open, and only open->close is earned by the NEW book
                    if self.held:
                        r = self._ret(self.held, self.px.loc[prev], open_d)
                        if r is not None:
                            self.nav *= (1.0 + r + carry)
                    elif carry:
                        self.nav *= (1.0 + carry)
                    new, turn = self.pending
                    held_before = dict(self.held)
                    # cost may be a scalar rate or a callable pricing THIS decision
                    # (prev, new, d) -- the ImpactCost contract of the capacity ladder
                    rate = (self.cost(self.held, new, d) if callable(self.cost)
                            else self.cost)
                    self.nav *= (1.0 - rate * turn)
                    self.turnover_sum += turn
                    self.n_fill += 1
                    self.held, self.pending = new, None
                    filled = True
                    self.fill_rosters[str(d.date())] = {
                        "entered": sorted(set(new) - set(held_before)),
                        "exited": sorted(set(held_before) - set(new)),
                        "kept": sorted(set(held_before) & set(new)),
                        "n_before": len(held_before),
                        "n_after": len(new),
                        "scale_before": round(float(sum(held_before.values())), 6),
                        "scale_after": round(float(sum(new.values())), 6),
                        "turnover": round(float(turn), 6),
                    }
                    r = self._ret(self.held, open_d, self.px.loc[d])
                    if r is not None:
                        self.nav *= (1.0 + r)
                elif self.held:
                    r = self._ret(self.held, self.px.loc[prev], self.px.loc[d])
                    if r is not None:
                        self.nav *= (1.0 + r + carry)
                elif carry:
                    self.nav *= (1.0 + carry)
            invested = float(sum(self.held.values()))
            marks.append((d, {
                "nav": self.nav,
                "cash": max(0.0, 1.0 - invested),
                "cash_start": round(cash_start, 6) if i > 0 else 1.0,
                "carry": round(carry, 10) if i > 0 else 0.0,
                "n_held": len(self.held),
                "filled": filled,
                "turn": round(float(turn), 6),
                # r1853: which names this mark was priced on, so _indexed can fingerprint
                # exactly those closes instead of the whole panel
                "held_names": sorted(self.held),
            }))
            if d in rebal_days:
                self._decide(d)
        return marks

    @property
    def mean_turnover(self):
        return self.turnover_sum / self.n_fill if self.n_fill else 0.0


def date_grid(px, rebal):
    dates = [d for d in px.index if d >= pd.Timestamp(R.START)]
    return dates, set(dates[::rebal])


BENCH_EXEC = ("decide on the book's own 20-bar grid -> fill at the next open -> equal "
              "weights restored at that fill; cost charged on the turnover it takes")


def _bench_frames(dates):
    """Open/close faces of the four span exposures, re-indexed onto the book's bars.

    The keys come from etf_book_spanning.SPAN rather than a copy: the annual spanning
    study and this daily benchmark must price the SAME basket, and a code change in one
    place has to move the other (pinned by a selftest leg).
    """
    close_b, open_b, n_flip = S.load_span_frames()
    keys = [code for _k, code, _l in S.SPAN]
    idx = pd.DatetimeIndex(list(dates))
    px_b = close_b.reindex(columns=keys)
    op_b = open_b.reindex(columns=keys)
    px_b = px_b.reindex(px_b.index.union(idx)).ffill().reindex(idx)
    op_b = op_b.reindex(op_b.index.union(idx)).ffill().reindex(idx)
    return px_b, op_b, keys, n_flip


def bench_block(dates, rebal_days, base_bar, cost=None):
    """Equal-weight four-ETF basket accrued on the book's grid, rebased to `base_bar`.

    This is the daily form of the question r1312 could only answer annually: is the
    shipped book beating a basket a human could hold instead of it? Both arms ride the
    same decision bars, the same next-open fill and the same fixed-weight convention, so
    a gap is a portfolio difference and not a calendar difference.

    Turnover is measured on the WEIGHT DRIFT that build-up produces between fills. Both
    arms charge it at the fill (`cost x turnover`), so `rebalance_friction` publishes the
    SIZE of that charge -- not an extra one (the pre-r1585 note claimed "charged on neither
    arm" while the loop below multiplied by it, and a selftest leg was written to that
    claim; it could only pass while the window held no fill).
    """
    cost = CONFIG["cost_per_side"] if cost is None else cost
    px_b, op_b, keys, n_flip = _bench_frames(dates)
    w = {k: 1.0 / len(keys) for k in keys}
    # a buy-and-hold basket is invested from its first bar: without an opening position the
    # arm would sit flat until the first grid decision and publish a 1.0 line (r1261 class
    # of silent no-op, caught by the "basket actually moved" leg).
    nav, held, pending = 1.0, dict(w), None
    last_fill_px = {k: float(px_b.loc[dates[0], k]) for k in keys}
    rows, turns = [], []
    for i, d in enumerate(dates):
        filled = False
        turn_here = 0.0
        if i > 0:
            prev = dates[i - 1]
            open_d = op_b.loc[d].where(np.isfinite(op_b.loc[d]), px_b.loc[d])
            if pending is not None:
                new, turn = pending
                turn_here = float(turn)
                if held:
                    r = _leg(held, px_b.loc[prev], open_d)
                    if r is not None:
                        nav *= (1.0 + r)
                nav *= (1.0 - cost * turn)
                turns.append(turn)
                held, pending = new, None
                filled = True
                last_fill_px = open_d.to_dict()
                r = _leg(held, open_d, px_b.loc[d])
                if r is not None:
                    nav *= (1.0 + r)
            elif held:
                r = _leg(held, px_b.loc[prev], px_b.loc[d])
                if r is not None:
                    nav *= (1.0 + r)
        if d in rebal_days and last_fill_px:
            # weight drift since the fill is what a real equal-weight basket re-equalises
            drifted, tot = {}, 0.0
            for k in keys:
                a, b = last_fill_px.get(k), px_b.loc[d].get(k)
                if np.isfinite(a) and np.isfinite(b) and a > 0:
                    drifted[k] = w[k] * float(b) / float(a)
                    tot += drifted[k]
            turn = 0.0
            if tot > 0:
                drift_w = {k: v / tot for k, v in drifted.items()}
                turn = 0.5 * sum(abs(drift_w.get(k, 0.0) - w[k]) for k in keys)
            pending = (dict(w), turn)
        rows.append((d, {"nav": nav, "filled": filled, "turn": turn_here}))
    base = None
    bars = []
    for d, m in rows:
        bar = str(d.date())
        if base is None:
            if bar != base_bar:
                continue
            base = m["nav"]
        bars.append({"bar": bar, "nav": round(m["nav"] / base, 10),
                     "filled": m["filled"], "turn": round(float(m.get("turn") or 0.0), 10)})
    mean_turn = float(np.mean(turns)) if turns else 0.0
    per_year = 244.0 / CONFIG["rebal"]
    return {
        "keys": keys,
        "labels": {code: lbl for _k, code, lbl in S.SPAN},
        "weights": "equal (1/4 each), restored at every fill",
        "execution": BENCH_EXEC,
        "source": "scripts/etf_book_spanning.py SPAN",
        "panel_flips_repaired": n_flip,
        "bars": bars,
        "rebalance_friction": {
            "turnover_per_decision": round(mean_turn, 6),
            "bp_per_year_charged": round(mean_turn * cost * per_year * 10000.0, 3),
            "charged": True,
            "note": ("weight drift a real equal-weight basket must re-equalise. It IS booked: "
                     "this basket pays `cost x turnover` at every fill, and so does the book "
                     "-- the same convention on both arms. The number beside this note is the "
                     "size of that charge, not an extra one to add on top (the old wording said "
                     "'charged on neither arm' while the fill loop multiplied by it)."),
        },
        "decisions": len(turns),
    }


def _excess(book_nav, bench_nav):
    """Book's lead over the basket as a fraction of the BASKET, not a difference."""
    if not np.isfinite(bench_nav) or bench_nav == 0:
        return None
    return book_nav / bench_nav - 1.0


def excess_series(dates, marks, rebal_days):
    """Daily book-minus-basket returns across the WHOLE grid.

    The published marks are a prefix of this series, so its dispersion is the only
    defensible prior for "how big must the spread be before it means anything" while
    the ledger itself still holds a handful of bars. Dispersion measured off three
    forward bars would be noise wearing a number.
    """
    first = str(dates[0].date())
    book = _indexed(marks, first)
    bench = {b["bar"]: b["nav"] for b in bench_block(dates, rebal_days, first)["bars"]}
    out, prev = [], None
    for b in book:
        bn = bench.get(b["bar"])
        if bn is None or not np.isfinite(bn) or bn <= 0:
            continue
        cur = (b["nav"], float(bn))
        if prev is not None and prev[0] > 0 and prev[1] > 0:
            out.append(cur[0] / prev[0] / (cur[1] / prev[1]) - 1.0)
        prev = cur
    return out


def _dig(obj, path):
    for k in path:
        if not isinstance(obj, dict) or k not in obj:
            return None
        obj = obj[k]
    return obj


def power_table(sd_annual, horizons=POWER_HORIZONS, candidates=POWER_CANDIDATES,
                root=None):
    """The reader's version of the bars-needed table (r1316).

    `bars_needed_for_edge` answers "how long until a t=2 test" and the honest answer
    over this ledger's 8.46%/yr excess dispersion is 7,758 bars (31.8 years) for a
    3pp edge -- a number nobody can act on. The reverse question is answerable today:

      smallest edge this ledger could resolve at 80% power inside H bars
            E = POWER_Z * sd_annual / sqrt(H / BARS_PER_YEAR)
      years until a candidate edge E reaches 80% power
            Y = (POWER_Z * sd_annual / E)**2

    Candidate edges are READ from this repo's own studies (units: the stored field is
    a fraction, converted to pp here and labelled), never typed into this table. A
    missing source is omitted with its reason instead of being filled in.
    """
    root = root or PATHS.root
    out = {"units": {"sd_annual_pct": "percent per year",
                     "min_detectable_edge_pp": "percentage points per year",
                     "years_for_80pct_power": "years"},
           "power": 0.80, "alpha_two_sided": 0.05, "z": POWER_Z,
           "annual_vol_pct": round(sd_annual * 100, 3),
           "min_detectable_edge_pp": {}, "years_for_80pct_power": {},
           "candidate_sources": {}}
    if not np.isfinite(sd_annual) or sd_annual <= 0:
        out["available"] = False
        out["reason"] = "no dispersion to price power against"
        return out
    for label, n in horizons:
        out["min_detectable_edge_pp"][label] = round(
            POWER_Z * sd_annual / np.sqrt(n / BARS_PER_YEAR) * 100, 3)
    for name, rel, path in candidates:
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                raw = _dig(json.load(fh), path)
        except Exception as e:
            out["candidate_sources"][name] = {"omitted": "unreadable:%s" % type(e).__name__}
            continue
        if not isinstance(raw, (int, float)) or not np.isfinite(float(raw)) or raw <= 0:
            out["candidate_sources"][name] = {"omitted": "not a positive edge in %s" % rel}
            continue
        years = (POWER_Z * sd_annual / float(raw)) ** 2
        out["years_for_80pct_power"][name] = round(years, 1)
        out["candidate_sources"][name] = {"file": rel, "field": ".".join(path),
                                          "edge_pp_per_year": round(float(raw) * 100, 3)}
    out["available"] = True
    out["read"] = ("a spread inside these bands is not evidence either way: at 12 months "
                   "this ledger can only resolve edges above its 1y band, and the two "
                   "edges this book actually published need years, not months")
    return out


def significance(dates, marks, rebal_days, n_published, edges=SIG_EDGES):
    """How many bars before the published spread could mean anything.

    A spread with no noise floor gets read as an edge, and the first forward reading was
    +0.75pp over three bars. This block prices the floor from the parent series (the whole
    grid's excess dispersion), never from the published prefix -- a one-bar ledger would
    otherwise publish a zero-width band and call everything significant. Three identities:

      bars needed for a t=2 test of an edge E      N = (T*BARS_PER_YEAR*sd / E)**2
      95% band of a spread accumulated over n bars 1.96 * sd * sqrt(n)
      smallest edge visible inside a fixed horizon E = T*BARS_PER_YEAR*sd / sqrt(N)

    The last one is the reading a holder needs: inside a horizon they actually keep, what
    is the smallest edge this series could resolve at all.
    """
    ex = np.asarray(excess_series(dates, marks, rebal_days), dtype=float)
    if len(ex) < 3 or not np.all(np.isfinite(ex)):
        return {"available": False, "reason": "excess series too short or non-finite",
                "bars_used": int(len(ex))}
    sd = float(np.std(ex, ddof=1))
    if not np.isfinite(sd) or sd <= 0:
        return {"available": False, "reason": "zero dispersion", "bars_used": int(len(ex))}
    ann = sd * np.sqrt(BARS_PER_YEAR)
    need = {}
    for e in edges:
        need["%gpp/yr" % (e * 100)] = int(np.ceil((T_CRIT * BARS_PER_YEAR * sd / e) ** 2))
    band = {}
    for label, n in (("1m", 20), ("3m", 60), ("1y", 244), ("3y", 732)):
        band[label] = round(1.96 * sd * np.sqrt(n) * 100, 3)
    detectable = {}
    for label, n in (("1y", 244), ("3y", 732), ("5y", 1220)):
        detectable[label] = round(T_CRIT * BARS_PER_YEAR * sd / np.sqrt(n) * 100, 3)
    book_all = _indexed(marks, str(dates[0].date()))
    n_bars = len(book_all)
    hist = None
    if n_bars:
        g = book_all[-1]["nav"] / book_all[0]["nav"]
        if np.isfinite(g) and g > 0:
            hist = round((g ** (BARS_PER_YEAR / n_bars) - 1.0) * 100, 3)
    return {
        "available": True,
        "bars_used": int(len(ex)),
        "windows": ("%s..%s" % (book_all[0]["bar"], book_all[-1]["bar"])) if n_bars else "",
        "daily_vol_pct": round(sd * 100, 5),
        "annual_vol_pct": round(ann * 100, 3),
        "noise_band_pp": band,
        "noise_band_pp_at_published": round(1.96 * sd * np.sqrt(max(n_published, 1)) * 100, 3),
        "published_bars": int(n_published),
        "bars_needed_for_edge": need,
        "min_detectable_edge_pp": detectable,
        "power": power_table(ann),
        "book_cagr_pct_on_same_window": hist,
        "read": ("a spread smaller than the band at the bar count it was measured over is "
                 "indistinguishable from noise; the band shrinks as sqrt(bars), not faster"),
    }


def _sig_line(led):
    """The line that stops a 3-bar spread from being read as an edge."""
    sig = (led.get("benchmark") or {}).get("significance") or {}
    if not sig.get("available"):
        return "SIGNIFICANCE: unavailable (%s)" % (sig.get("reason") or "no block")
    need = sig.get("bars_needed_for_edge") or {}
    want = ", ".join("%s %d bars" % (k, v) for k, v in need.items())
    det = sig.get("min_detectable_edge_pp") or {}
    det_txt = ("; smallest edge visible inside %s" %
               ", ".join("%s %.1fpp/yr" % (k, v) for k, v in det.items())) if det else ""
    latest = (led.get("benchmark") or {}).get("latest") or {}
    return ("SIGNIFICANCE: excess vol %.2f%%/yr over %d bars (%s) -> %s at t=2%s; "
            "this ledger's %d bars carry a +-%.2fpp band, published spread %spp" % (
                sig.get("annual_vol_pct") if sig.get("annual_vol_pct") else float("nan"),
                sig.get("bars_used"),
                sig.get("windows"),
                want, det_txt,
                sig.get("published_bars") or 0,
                sig.get("noise_band_pp_at_published")
                if sig.get("noise_band_pp_at_published") else float("nan"),
                latest.get("excess_pp") if latest.get("excess_pp") is not None else "n/a"))


def _power_line(led):
    """The reverse question: inside a horizon a holder will actually keep, what can
    this ledger resolve -- and how long until the edges it published could be seen?"""
    sig = (led.get("benchmark") or {}).get("significance") or {}
    pw = sig.get("power") or {}
    if not pw.get("available"):
        return "POWER: unavailable (%s)" % (pw.get("reason") or "no block")
    mde = pw.get("min_detectable_edge_pp") or {}
    yrs = pw.get("years_for_80pct_power") or {}
    src = pw.get("candidate_sources") or {}
    mde_txt = ", ".join("%s %.1fpp/yr" % (k, v) for k, v in mde.items())
    yrs_txt = ", ".join(
        "%s %s -> %s y" % (k.split(" (")[0], src.get(k, {}).get("edge_pp_per_year", "?"),
                           v) for k, v in yrs.items()) or "no candidate edge readable"
    return ("POWER (80%% at 5%% two-sided, sd %.2f%%/yr): smallest edge this ledger can "
            "resolve is %s; the edges it published need %s"
            % (pw.get("annual_vol_pct") or float("nan"), mde_txt, yrs_txt))


def _attach_sig(led, sig):
    if led.get("benchmark") is not None:
        led["benchmark"]["significance"] = sig
    return led


def bench_drift(published, fresh, tol=DRIFT_TOL):
    """Faces of the published benchmark block that no longer re-derive."""
    if not published:
        return []
    old = {b.get("bar"): b for b in (published.get("bars") or [])}
    faces, worst = [], 0.0
    for b in (fresh.get("bars") or []):
        o = old.get(b["bar"])
        if o is None:
            continue
        d = abs(float(b["nav"]) - float(o.get("nav", 0.0)))
        worst = max(worst, d)
        if d > tol:
            faces.append("%s:%.3e" % (b["bar"], d))
    return faces[:20]


def published_bars(led):
    """The ledger bars still being policed: a withdrawn mark stays in the record but is inert.

    r1243: one published mark (2026-11-02) was priced on a bar the panel's coverage gate has
    since refused. Deleting it would rewrite the record, so it stays with `withdrawn: True`
    and stops entering the settled/provisional partition -- otherwise it is "the newest
    published bar" forever, every later run calls the newest REAL bar provisional too, and the
    ledger can never close a bar again.
    """
    return [b for b in (led.get("bars") or []) if not b.get("withdrawn")]


def pending_fill(fwd, dates, marks, capital=None, nav=None):
    """The book decided at a close that has not filled yet -- and what the fill costs.

    r1571: the ledger published `book_in_force` (the book decided at the last grid bar)
    beside a bar row whose `cash` still belongs to the book held DURING that bar. Measured
    2026-11-11: book_in_force scale 0.9094 / 12 names, while that bar's own row says cash
    0.2992 (a 0.7008-scale book) and `filled: false`. Both numbers are true -- the decision
    fills at the next open -- but nothing on either face said so, so a reader could not
    tell "the book changed" from "the ledger is stale". The engine has always carried this
    state (`Forward.pending`); this publishes it.

    `fills_at_bar` is None when the panel ends on the decision bar: the fill has no date
    yet, and writing the decision bar there would claim a fill that cannot have happened.
    `capital` turns the cost into money; the ledger's nav is an index, not a currency, so
    without it only the basis-point figure is honest.
    """
    if getattr(fwd, "pending", None) is None:
        return None
    new, turn = fwd.pending
    dec = dict(getattr(fwd, "last_decision", None) or {})
    decided = dec.get("bar")
    seq = [str(d.date()) for d in dates]
    nxt = None
    if decided:
        if decided in seq:
            i = seq.index(decided)
            nxt = seq[i + 1] if i + 1 < len(seq) else None
        else:                                   # decision bar not on this panel
            later = [d for d in seq if d > decided]
            nxt = later[0] if later else None
    held = dict(getattr(fwd, "held", None) or {})
    new = dict(new or {})
    # `marks` accrue from the panel's first bar; the ledger re-indexes to 1.0 at the
    # seed bar, so the money has to come from the published bar, not the raw mark.
    nav = (float(nav) if nav is not None
           else (float(marks[-1][1]["nav"]) if marks else 1.0))
    cost = float(turn) * float(CONFIG["cost_per_side"])
    return {
        "decided_bar": decided,
        "fills_at_bar": nxt,
        "pending_scale": round(float(sum(new.values())), 6),
        "pending_names": sorted(new),
        "n_pending": len(new),
        "held_scale": round(float(sum(held.values())), 6),
        "held_cash": round(max(0.0, 1.0 - float(sum(held.values()))), 6),
        "names_added": sorted(set(new) - set(held)),
        "names_dropped": sorted(set(held) - set(new)),
        "turnover": round(float(turn), 6),
        "cost_bp_of_nav": round(cost * 1e4, 2),
        "cost_cny": (None if not capital
                     else round(cost * nav * float(capital), 2)),
        "capital_cny": (None if not capital else float(capital)),
        "marked_bar": str(marks[-1][0].date()) if marks else None,
        "marked_bar_holds": "the book held DURING that bar; the pending book fills after it",
        "cost_basis": "turnover x %g per side x nav at the close of the decision bar"
                      % float(CONFIG["cost_per_side"]),
    }


def next_trading_day(cal_dates, anchor):
    """First trading day strictly after `anchor` (ISO strings); None when unreadable."""
    if not anchor:
        return None
    for d in cal_dates or []:
        if str(d) > str(anchor):
            return str(d)
    return None


def fill_day_note(pf, cal_dates=None, today=None):
    """What a face should say about the fill date while the panel has not reached it.

    r1584: `fills_at_bar` is None for two opposite worlds -- the next session has not
    opened yet, or it opened this morning and that day's close bar is simply not in the
    price panel. On 2026-11-12 the CEO sheet printed "next bar has not appeared (no
    fillable date yet)" while the sheet's own headline told the reader to trade today;
    the official calendar already carries the one date that settles it. Pure text (no
    markdown) so the console line and the sheet can both print it verbatim.
    """
    if not pf or pf.get("fills_at_bar"):
        return None
    nxt = next_trading_day(cal_dates, pf.get("decided_bar"))
    if not nxt:
        return None
    if today and nxt <= str(today)[:10]:
        return ("成交日 %s（已开盘）：账本要等这一天收盘的 bar 才入账，"
                "所以这里仍是「待成交」，不是「还没到日子」" % nxt)
    return "成交日 %s：这一天开盘时才成交" % nxt


def pending_fill_line(pf, cal_dates=None, today=None):
    """One sentence a human face can print; None-safe so a missing record is not a blank.

    ASCII money (CNY) on purpose: this string is printed to a console as well as written
    into a utf-8 page, and a '¥' here kills the print on a GBK terminal.
    """
    if not pf:
        return "没有待成交的书：账本当前的 book_in_force 就是它已经持有的那本。"
    at = pf.get("fills_at_bar")
    note = fill_day_note(pf, cal_dates, today)
    money = ("，¥%s" % format(int(round(float(pf["cost_cny"]))), ",")
             ) if pf.get("cost_cny") is not None else ""
    money = money.replace("¥", "CNY ")
    if at:
        head = "%s 收盘决策 → %s 开盘成交" % (pf.get("decided_bar") or "?", at)
    elif note:
        head = "%s 收盘决策 → %s" % (pf.get("decided_bar") or "?", note)
    else:
        head = ("%s 收盘决策 → 下一根 bar 还没出现，尚无可成交日期"
                % (pf.get("decided_bar") or "?"))
    return ("%s｜k=%.4f（现金 %.1f%%→%.1f%%）｜换手 %.4f＝%.2fbp%s"
            "｜进 %d 名/出 %d 名"
            % (head,
               float(pf.get("pending_scale") or 0.0),
               100.0 * float(pf.get("held_cash") or 0.0),
               100.0 * (1.0 - float(pf.get("pending_scale") or 0.0)),
               float(pf.get("turnover") or 0.0), float(pf.get("cost_bp_of_nav") or 0.0),
               money,
               len(pf.get("names_added") or []), len(pf.get("names_dropped") or [])))


def _attach_roster(entry, roster, source):
    """Copy the engine's roster onto a receipt, but only if it is the same trade.

    The turnover printed on the record and the turnover the engine measured on that fill
    bar both describe the same trade from opposite ends; if they disagree the roster
    belongs to another book and attaching it would be an invented receipt.
    """
    if not roster:
        return False
    try:
        same = abs(float(roster.get("turnover") or 0.0)
                   - float(entry.get("turnover") or 0.0)) <= 1e-6
    except (TypeError, ValueError):
        same = False
    if not same:
        return False
    entry["roster"] = {
        "entered": list(roster.get("entered") or []),
        "exited": list(roster.get("exited") or []),
        "kept": list(roster.get("kept") or []),
        "n_before": roster.get("n_before"),
        "n_after": roster.get("n_after"),
        "scale_before": roster.get("scale_before"),
        "scale_after": roster.get("scale_after"),
        "turnover": roster.get("turnover"),
        "source": source,
    }
    return True


def sync_fill_log(led, rosters=None):
    """Every row marked `filled` gets one append-only record of what that fill cost (r1572).

    r1571 published the *pending* fill; nothing kept the promise once it landed. On the bar
    after the decision the engine consumes `pending`, so the record disappeared exactly at
    the moment a reader could check whether the trade described on yesterday's sheet is the
    trade the ledger actually marked. The rows carry `filled`/`turn` but never money, and the
    rows are re-derived on every run -- a fill recorded only as a transient block is not a
    record.

    Appended once per filled bar, never rewritten; returns the entries added this call.

    r1585: a receipt that names the cost but not the trade is half a receipt -- the account
    kept `turnover` and lost the roster, because the engine drops `pending` on the fill bar
    and `books` keeps only the book now in force. Callers pass the roster the engine
    measured (`Forward.fill_rosters`); receipts already published without one get theirs
    attached from the same deterministic replay, and only when the turnovers agree.
    """
    rows = published_bars(led)
    log = list(led.get("fill_log") or [])
    have = {e.get("bar") for e in log}
    capital = (led.get("seed") or {}).get("capital_cny")
    rosters = rosters or {}
    added = []
    for b in rows:
        bar = b.get("bar")
        if not b.get("filled") or not bar or bar in have:
            continue
        turn = float(b.get("turn") or 0.0)
        cost = turn * float(CONFIG["cost_per_side"])
        entry = {
            "bar": bar,
            "fills_at_bar": bar,
            "turnover": round(turn, 6),
            "cost_bp_of_nav": round(cost * 1e4, 2),
            "capital_cny": None if not capital else float(capital),
            "cost_cny": (None if (abs(float(cost)) < 1e-12 or not capital)
                         else round(cost * float(b.get("nav") or 1.0) * float(capital), 2)),
            "basis": "turnover x %g per side x nav of the bar that fills it"
                     % float(CONFIG["cost_per_side"]),
        }
        if _attach_roster(entry, rosters.get(bar), "engine state at the fill"):
            entry["roster"]["derived_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        log.append(entry)
        added.append(entry)
    for entry in log:
        if entry.get("roster"):
            continue
        roster = rosters.get(entry.get("bar"))
        if _attach_roster(entry, roster, "deterministic replay of the same panel"):
            entry["roster"]["derived_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            entry["roster"]["note"] = ("this receipt was published before rosters existed; "
                                       "the names are the engine's own replay of the same "
                                       "panel, attached only because the turnover matches")
    log.sort(key=lambda e: e.get("bar") or "")
    led["fill_log"] = log
    return added


def pending_fill_audit(led):
    """Does the published pending-fill record still describe THIS ledger?(r1572)

    Re-derived from the ledger's own rows and the module constants that produced them: the
    record may not claim a fill date without a row, may not leave a decision stranded once
    the panel has moved past it, and its held exposure has to be the cash printed on the
    decision bar's own row -- that pairing is the whole reason the record exists.

    Returns a dict a caller can publish: `ok`, one-word `code`, `problems[]`, `checked{}`.
    """
    pf = led.get("pending_fill")
    bars = published_bars(led)
    rows = {b.get("bar"): b for b in bars}
    head = bars[-1] if bars else None
    problems = []
    checked = {"head_bar": (head or {}).get("bar"), "has_pending": pf is not None}
    if pf is None:
        return {"ok": True, "code": "no_pending", "problems": [], "checked": checked}

    decided = pf.get("decided_bar")
    fills = pf.get("fills_at_bar")
    turn = float(pf.get("turnover") or 0.0)
    checked.update({"decided_bar": decided, "fills_at_bar": fills, "turnover": turn})
    if not decided or decided not in rows:
        problems.append("decision bar %r has no row in the ledger" % (decided,))
    else:
        row = rows[decided]
        if abs(float(pf.get("held_cash") or 0.0) - float(row.get("cash") or 0.0)) > 5e-6:
            problems.append("held_cash %.6f is not the cash printed on %s (%.6f)"
                            % (float(pf.get("held_cash") or 0.0), decided,
                               float(row.get("cash") or 0.0)))
    if head is not None:
        if decided and decided > head.get("bar"):
            problems.append("decision bar %s is after the last row %s"
                            % (decided, head.get("bar")))
        if fills is None:
            if decided and decided != head.get("bar"):
                problems.append("decision %s has no fill date while the ledger moved on to %s"
                                % (decided, head.get("bar")))
        elif fills <= decided:
            problems.append("fill date %s is not after the decision %s" % (fills, decided))
        elif fills in rows:
            row = rows[fills]
            if row.get("filled") is not True:
                problems.append("fill date %s has arrived but its row is not filled" % fills)
            elif abs(float(row.get("turn") or 0.0) - turn) > 1e-6:
                problems.append("fill row %s turned %.6f, the pending record says %.6f"
                                % (fills, float(row.get("turn") or 0.0), turn))
            elif fills not in {e.get("bar") for e in (led.get("fill_log") or [])}:
                problems.append("fill %s is not in the fill log" % fills)
    bp = turn * float(CONFIG["cost_per_side"]) * 1e4
    if abs(float(pf.get("cost_bp_of_nav") or 0.0) - bp) > 0.01:
        problems.append("cost %.2fbp is not turnover x per-side (%.2fbp)"
                        % (float(pf.get("cost_bp_of_nav") or 0.0), bp))
    capital = pf.get("capital_cny")
    if pf.get("cost_cny") is not None and capital and decided in rows:
        want = (turn * float(CONFIG["cost_per_side"])
                * float(rows[decided].get("nav") or 1.0) * float(capital))
        if abs(float(pf["cost_cny"]) - want) > 2.0:
            problems.append("money %.2f is not the cost on %s's own nav (%.2f)"
                            % (float(pf["cost_cny"]), decided, want))
    added = set(pf.get("names_added") or [])
    dropped = set(pf.get("names_dropped") or [])
    pending = set(pf.get("pending_names") or [])
    if int(pf.get("n_pending") or 0) != len(pending):
        problems.append("n_pending %s != %d names" % (pf.get("n_pending"), len(pending)))
    if added & dropped:
        problems.append("names both added and dropped: %s" % sorted(added & dropped))
    if not added <= pending:
        problems.append("names added that are not in the pending book: %s"
                        % sorted(added - pending))
    if dropped & pending:
        problems.append("names dropped that are in the pending book: %s"
                        % sorted(dropped & pending))
    return {"ok": not problems, "code": "ok" if not problems else "defect",
            "problems": problems, "checked": checked}


def fill_log_audit(led):
    """Does every receipt name the trade it charged for, and is the roster self-consistent?

    r1585: the roster is re-derived on every run from the same panel, so a receipt without
    one is a published defect rather than a documented limitation -- and a roster that does
    not reconstruct its own book sizes (before = exited + kept, after = entered + kept) or
    the row's own `n_held` is a roster of a different trade.
    """
    problems = []
    bars = {b.get("bar"): b for b in published_bars(led)}
    entries = list(led.get("fill_log") or [])
    for e in entries:
        bar = e.get("bar")
        ro = e.get("roster")
        if not ro:
            problems.append("fill %s carries no roster: the receipt names the cost of a "
                            "trade but not the names in it" % (bar,))
            continue
        ent = set(ro.get("entered") or [])
        ex = set(ro.get("exited") or [])
        kept = set(ro.get("kept") or [])
        if ent & ex:
            problems.append("fill %s: %s both entered and exited" % (bar, sorted(ent & ex)))
        if kept & (ent | ex):
            problems.append("fill %s: kept names also moved: %s"
                            % (bar, sorted(kept & (ent | ex))))
        if ro.get("n_before") != len(ex) + len(kept):
            problems.append("fill %s: before-book %s != exited %d + kept %d"
                            % (bar, ro.get("n_before"), len(ex), len(kept)))
        if ro.get("n_after") != len(ent) + len(kept):
            problems.append("fill %s: after-book %s != entered %d + kept %d"
                            % (bar, ro.get("n_after"), len(ent), len(kept)))
        if abs(float(ro.get("turnover") or 0.0) - float(e.get("turnover") or 0.0)) > 1e-6:
            problems.append("fill %s: roster turnover %.6f != receipt %.6f"
                            % (bar, float(ro.get("turnover") or 0.0),
                               float(e.get("turnover") or 0.0)))
        row = bars.get(bar)
        if row is not None and row.get("n_held") is not None:
            if int(row.get("n_held")) != int(ro.get("n_after")):
                problems.append("fill %s: roster holds %s names, the bar holds %s"
                                % (bar, ro.get("n_after"), row.get("n_held")))
    return {"ok": not problems, "code": "ok" if not problems else "defect",
            "problems": problems,
            "checked": {"entries": len(entries),
                        "bars": [e.get("bar") for e in entries]}}


def partition_settled(bars, panel_last_date, carry_last=None):
    """(settled, provisional) published bar dates -- the ONE implementation.

    A bar is provisional if it is the newest published bar or if its date is the newest
    date in the panel: either way more prints for that date can still arrive. Everything
    older has stopped gaining symbols and must reproduce exactly. The settle audit imports
    this rather than deciding settledness a second time (E270: one rule spelled twice is
    not two rules).

    r1372: `carry_last` extends the same question to the leg that prices the cash -- a bar
    later than the last bar the repo ladder can price rode a forward-filled rate, so its
    mark is still filling even when the price panel has moved on.
    """
    bars = list(bars)
    if not bars:
        return [], []
    newest = bars[-1]
    provisional = [b for b in bars
                   if b == newest or b == panel_last_date
                   or (carry_last and b > carry_last)]
    settled = [b for b in bars if b not in provisional]
    return settled, provisional


def born_provisional(published, new_bars, panel_last_date, carry_last=None):
    """Which newly published bars must be born provisional -- the settle rule, asked once.

    r1404: `run` used to flag a new bar provisional only when it was the price panel's
    own newest date (`bar == panel_last`). That is a SECOND spelling of settledness:
    `partition_settled` also holds a bar provisional while the repo ladder cannot price
    it. So a bar published during a cash-leg outage was born SETTLED, and when the
    ladder refilled the gate could only see "a settled mark no longer re-derives" and
    offer `--rebase` -- which is how 2026-11-05's mark was rewritten on 2026-11-07
    instead of being restated. Asking the same splitter to answer both questions is the
    fix: a bar is born filling iff the gate would call it filling.
    """
    bars = [str(b) for b in published] + [str(b) for b in new_bars]
    if not new_bars:
        return set()
    _, prov = partition_settled(sorted(bars), panel_last_date, carry_last)
    return {str(b) for b in prov}


def rebase_rows(published, faces, fresh):
    """The bar-by-bar before/after a `--rebase` is about to overwrite -- kept, not lost.

    r1404: `--rebase` sets `led["bars"]` to the freshly derived series, so the value the
    LEDGER had published for a rewritten bar survived only inside a `max_abs` and a
    "2026-11-05:1.162e-06" string. Two marks were rewritten that way (2026-10-30 on 11-05,
    2026-11-05 on 11-07) and neither published value is recoverable from the ledger any
    more -- the same loss `restate_provisional` exists to prevent. A rewrite is allowed (a
    real revision is a real revision), but it has to be auditable: this returns one row per
    blocking face that names a published bar with a fresh mark, carrying both values. A face
    whose bar has no fresh mark (a `:missing` face, or a benchmark face) produces no row --
    this never invents a value it did not see.
    """
    pub = {b["bar"]: b for b in (published or [])}
    rows = []
    for f in faces or []:
        bar = str(f).split(":")[0]
        p, fr = pub.get(bar), (fresh or {}).get(bar)
        if p is None or fr is None:
            continue
        rows.append({
            "bar": bar,
            "nav_published": p.get("nav"),
            "nav_settled": fr.get("nav"),
            "delta": round(abs(float(fr["nav"]) - float(p["nav"])), 12),
            "was_provisional": bool(p.get("provisional")),
        })
    return rows


def rebase_audit(led):
    """How many published marks were rewritten, and is each old value still on file?

    The ledger is the book's record. `restatements` keeps both values by construction;
    `rebases` is the path that historically replaced them outright. This face counts both
    and says, per rewrite, whether the published value is still recoverable -- so "we
    rewrote the history twice" stops being folklore and becomes a number with a date on it.
    """
    rebases = led.get("rebases") or []
    restatements = [r for r in (led.get("restatements") or []) if r.get("type") != "withdrawn"]
    withdrawn = [r for r in (led.get("restatements") or []) if r.get("type") == "withdrawn"]
    per, lost = [], []
    for rb in rebases:
        rows = rb.get("rows") or []
        n_faces = int(rb.get("n_faces") or 0)
        recoverable = len(rows)
        missing = max(0, n_faces - recoverable)
        sample = [str(s).split(":")[0] for s in (rb.get("sample") or [])]
        for bar in sample[:missing]:
            lost.append({"bar": bar, "ts": rb.get("ts"), "why": "rebase without rows"})
        per.append({
            "ts": rb.get("ts"), "n_faces": n_faces,
            "histories_rewritten": recoverable, "values_unrecorded": missing,
            "max_abs": rb.get("max_abs"),
            "bars": [r["bar"] for r in rows] or sample,
            "bars_with_both_values": [r["bar"] for r in rows],
        })
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "published_bars": len(published_bars(led)),
        "ledger_status": led.get("status"),
        "rebases": per,
        "n_rebases": len(per),
        "rewritten_bars_total": sum(p["n_faces"] for p in per),
        "bars_with_both_values_total": sum(p["histories_rewritten"] for p in per),
        "unrecoverable_bars": lost,
        "restatements": [{"bar": r["bar"], "nav_published": r.get("nav_published"),
                          "nav_settled": r.get("nav_settled"), "delta": r.get("delta"),
                          "nav_factor_applied": r.get("nav_factor_applied"),
                          "later_rows_rescaled": r.get("later_rows_rescaled"),
                          "chain_intact": r.get("chain_intact"),
                          "ts": r.get("ts")} for r in restatements],
        "withdrawn": [{"bar": r["bar"], "ts": r.get("ts")} for r in withdrawn],
        # r1491: the same disclosure every reader of the ledger sees, kept beside the
        # rewrite count so "history moved and we said so" is one artifact, not two.
        "ledger_history": ledger_history(led),
        "verdict": ("every rewrite carries both values" if not lost else
                    "%d rewritten bar(s) have no recorded before-value" % len(lost)),
    }


def split_faces(faces, settled):
    """Drift faces split by whether the bar they name has settled (blocking) or not."""
    settled = set(settled)
    blocking, provisional = [], []
    for f in faces or []:
        bar = str(f).split(":")[0]
        (blocking if bar in settled else provisional).append(f)
    return blocking, provisional


def restate_provisional(led, rec, fresh, delta, panel_last_date, fresh_map=None):
    """Accept a settled re-derivation for a bar that was PUBLISHED while still filling.

    Recorded, never silent: the published value, the settled value, the delta and the
    panel date that was still growing are all kept. This is the one case where a
    published mark may move, and it is announced as a restatement rather than sold as a
    rebase -- `--rebase` rewrites history on purpose and stays reserved for a real
    settled-bar drift an operator has inspected.

    r1491: a bar in the MIDDLE of the series is not a single number -- every later nav is
    a compounded product that rides the restated one, so moving bar i without moving the
    rest of the chain leaves a published series whose later entries no longer re-derive
    (the panel re-prices them all, and the gate would read a legitimate restatement as a
    settled-bar drift and freeze the ledger). The later rows are therefore scaled by the
    factor the restatement implies, the factor and the row count are published on the row
    and in the record, and the moved chain is then MEASURED against the engine's own
    re-derivation when the caller passes `fresh_map` (bar -> fresh record): a rescale that
    is only asserted is the next defect. `later_rows_rescaled` of an entry written before
    this existed stays absent -- unknown is not zero.
    """
    nav_pub = rec.get("nav")
    bars = led.get("bars") or []
    i = None
    for k, b in enumerate(bars):
        if b is rec or (b.get("bar") == rec.get("bar") and b.get("nav") == nav_pub):
            i = k
            break
    factor, n_shift, n_kept = 1.0, 0, 0
    if i is not None and nav_pub not in (None, 0):
        factor = float(fresh["nav"]) / float(nav_pub)
        # a withdrawn row is inert and its published value is what the record keeps, so it
        # is never scaled; only the live chain behind the restated bar moves.
        for j in range(i + 1, len(bars)):
            b = bars[j]
            if b.get("withdrawn") or b.get("nav") is None:
                continue
            # r2865: a later row that already re-derives from the panel as it stands is
            # NOT riding the restated bar -- the run that appended it was derived from the
            # settled chain. Scaling it would move a correct mark off the panel, and the
            # chain gate would then freeze on the drift this loop just created (every
            # later row measured CHAIN BROKEN, 2026-12-20). Decide per row, on the fresh
            # map, which of the two cases this row is.
            fr = (fresh_map or {}).get(b.get("bar"))
            if fr is not None and fr.get("nav") is not None:
                gate = DRIFT_TOL + 1e-10 * (j - i) + 1e-12
                if abs(float(fr["nav"]) - float(b["nav"])) <= gate:
                    n_kept += 1
                    continue
            b["nav"] = round(float(b["nav"]) * factor, 10)
            n_shift += 1
    ent = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "bar": rec["bar"],
        "reason": "published while the panel for that date was still gaining symbols",
        "panel_last_date": panel_last_date,
        "nav_published": nav_pub,
        "nav_settled": fresh["nav"],
        "dd_published": rec.get("dd"),
        "cash_published": rec.get("cash"),
        "delta": round(float(delta), 12),
        "nav_factor_applied": round(factor, 12),
        "later_rows_rescaled": n_shift,
        "later_rows_kept": n_kept,
    }
    for k in ("nav", "cash", "carry", "n_held", "filled", "turn"):
        if k in fresh:
            rec[k] = fresh[k]
    # keep BOTH numbers on the row: the restatement list is what the producer audits, the
    # row is what every reader of the published series actually walks past.
    rec["nav_published"] = nav_pub
    rec["dd_published"] = ent["dd_published"]
    rec["cash_published"] = ent["cash_published"]
    rec["nav_factor_applied"] = ent["nav_factor_applied"]
    rec["later_rows_rescaled"] = n_shift
    rec["later_rows_kept"] = n_kept
    rec["provisional"] = False
    rec["restated_at"] = ent["ts"]
    if fresh_map is not None and i is not None:
        breaks, checked = [], 0
        for j in range(i + 1, len(bars)):
            fr = fresh_map.get(bars[j].get("bar"))
            if fr is None or bars[j].get("withdrawn") or bars[j].get("nav") is None:
                continue
            checked += 1
            # nav is stored at 10 decimals, so the product of a rounded factor carries a
            # rounding error that grows with distance from the restated bar -- the gate is
            # published instead of implied, and it is not a licence to accept a real gap.
            gate = DRIFT_TOL + 1e-10 * (j - i) + 1e-12
            if abs(float(fr["nav"]) - float(bars[j]["nav"])) > gate:
                breaks.append({"bar": bars[j]["bar"],
                               "expected_from_panel": fr["nav"],
                               "ledger_after_rescale": bars[j]["nav"], "gate": gate})
        ent["chain_checked_bars"] = checked
        ent["chain_intact"] = not breaks
        ent["chain_breaks"] = breaks
    led.setdefault("restatements", []).append(ent)
    return ent


def ledger_history(led):
    """What this ledger used to say about its own published bars -- rows first, record behind.

    r1491: the restatement record kept both values, but only in the producer's own list;
    a reader walking `bars` saw a single number either way, and a chain that had been
    scaled behind a restated bar looked exactly like one that had not. Rows are what a
    consumer walks, so they lead -- but an entry whose row predates row-level stamping is
    still a restatement and must not read as "none"; it is listed with `on_row: false`.
    """
    rows = [b for b in (led.get("bars") or [])]
    by_bar = {b.get("bar"): b for b in rows}
    entries = [r for r in (led.get("restatements") or []) if r.get("type") != "withdrawn"]
    withdrawn = [r for r in (led.get("restatements") or []) if r.get("type") == "withdrawn"]
    restated, seen = [], set()
    for ent in entries:
        bar = ent.get("bar")
        row = by_bar.get(bar) or {}
        on_row = row.get("nav_published") is not None or bool(row.get("restated_at"))
        pub = row.get("nav_published") if row.get("nav_published") is not None else ent.get("nav_published")
        stl = row.get("nav") if on_row else ent.get("nav_settled")
        fac = row.get("nav_factor_applied") if on_row else ent.get("nav_factor_applied")
        if fac is None and pub not in (None, 0) and stl is not None:
            fac = round(float(stl) / float(pub), 12)
        n_resc = (row.get("later_rows_rescaled") if on_row
                  else ent.get("later_rows_rescaled"))
        seen.add(bar)
        restated.append({
            "bar": bar, "on_row": bool(on_row),
            "nav_published": pub, "nav_settled": stl,
            "delta": ent.get("delta") if ent.get("delta") is not None else
            (None if pub is None or stl is None else round(abs(float(stl) - float(pub)), 12)),
            "nav_factor_applied": fac,
            "later_rows_rescaled": n_resc,
            "rescaled_known": n_resc is not None,
            "restated_at": row.get("restated_at") if on_row else ent.get("ts"),
            "chain_intact": ent.get("chain_intact"),
        })
    for b in rows:
        if b.get("bar") in seen:
            continue
        if b.get("nav_published") is None and not b.get("restated_at"):
            continue
        pub, stl = b.get("nav_published"), b.get("nav")
        fac = b.get("nav_factor_applied")
        if fac is None and pub not in (None, 0) and stl is not None:
            fac = round(float(stl) / float(pub), 12)
        restated.append({
            "bar": b.get("bar"), "on_row": True, "nav_published": pub, "nav_settled": stl,
            "delta": None if pub is None or stl is None
            else round(abs(float(stl) - float(pub)), 12),
            "nav_factor_applied": fac,
            "later_rows_rescaled": b.get("later_rows_rescaled"),
            "rescaled_known": b.get("later_rows_rescaled") is not None,
            "restated_at": b.get("restated_at"), "chain_intact": None,
        })
    restated.sort(key=lambda r: str(r.get("bar")))
    n_off_row = sum(1 for r in restated if not r["on_row"])
    return {
        "bars": len(rows),
        "restated_bars": restated,
        "n_restated": len(restated),
        "n_restated_on_row": len(restated) - n_off_row,
        "withdrawn": [{"bar": r.get("bar"), "ts": r.get("ts")} for r in withdrawn],
        "n_withdrawn": len(withdrawn),
        "verdict": ("no published bar has been restated" if not restated else
                    "%d published bar(s) were restated after publication%s" % (
                        len(restated),
                        "" if not n_off_row else
                        " (%d recorded before rows carried the published value)" % n_off_row)),
    }


def history_md(h):
    """One paragraph, the same words for stdout and for the audit face."""
    if not h["n_restated"]:
        return ("ledger history: %d published bar(s), none restated "
                "(rows walked, not assumed)" % h["bars"])
    parts = []
    for r in h["restated_bars"]:
        if r["nav_published"] is None or r["nav_settled"] is None:
            parts.append("%s: restated, one side of the pair not recorded" % r["bar"])
            continue
        parts.append("%s %.10f -> %.10f (factor %s, later rows rescaled: %s%s%s)" % (
            r["bar"], float(r["nav_published"]), float(r["nav_settled"]),
            "-" if r["nav_factor_applied"] is None else "%.10f" % r["nav_factor_applied"],
            r["later_rows_rescaled"] if r["rescaled_known"] else "not recorded",
            "" if r["on_row"] else ", row predates this record",
            "" if r.get("chain_intact") is None else
            (", chain intact" if r["chain_intact"] else ", CHAIN BROKEN")))
    return ("ledger history: %d of %d published bar(s) restated after publication | %s"
            % (h["n_restated"], h["bars"], " | ".join(parts)))


def withdraw_provisional(led, rec, panel_last_date):
    """Retire a mark published on a bar the panel has since REFUSED.

    `restate_provisional` covers one ending: the date was a real session, its panel was
    still filling, and it settles to a different number. This covers the other: the date
    never became a session the account could price at all (2026-11-02 carried 5 closes out
    of 1,613, and the panel's coverage gate has since dropped the row). The published value
    is kept -- deleting it would rewrite history -- and the record says why it will never be
    re-derived. One disclosed entry, then the mark is inert.
    """
    ent = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "bar": rec["bar"],
        "type": "withdrawn",
        "reason": ("published on a bar the panel's coverage gate has since refused; the "
                   "panel's last bar is earlier than this date, so it can never re-derive"),
        "panel_last_date": panel_last_date,
        "nav_published": rec.get("nav"),
        "dd_published": rec.get("dd"),
        "cash_published": rec.get("cash"),
    }
    rec["withdrawn"] = True
    rec["withdrawn_at"] = ent["ts"]
    rec["provisional"] = False
    led.setdefault("restatements", []).append(ent)
    return ent


def migrate_provisional(led):
    """Grandfather the newest published bar ONCE, for ledgers written before the flag existed.

    A bar published before this schema cannot say whether its panel was still filling, so
    the next run would read it as settled and freeze on a difference that is not a revision
    -- the deferred form of the false positive this rule removes. The newest bar is
    therefore treated as provisional exactly once and any difference is recorded as a
    restatement carrying both values. Older bars stay settled and must re-derive, so the
    gate keeps everything it can actually enforce. Self-disabling.
    """
    if led.get("provisional_flags") == PROVISIONAL_FLAG_VERSION:
        return led, None
    if not led.get("bars"):
        led["provisional_flags"] = PROVISIONAL_FLAG_VERSION
        return led, None
    # Which bars were priced on their OWN close-day panel is recoverable from the run log:
    # the first run whose last_bar is that bar is the run that appended it, and if its stamp
    # falls on the bar's own date the panel for that date had just closed and was still
    # gaining symbols (r1365 measured 1,710/1,725 symbols 43 min after the close). Those
    # bars were provisional in fact even though nothing recorded it.
    first_stamp = {}
    for r in led.get("runs") or []:
        lb = r.get("last_bar")
        if lb and lb not in first_stamp:
            first_stamp[lb] = str(r.get("ts") or "")[:10]
    flagged = [b for b in led["bars"] if first_stamp.get(b["bar"]) == b["bar"]]
    if not flagged:
        led["provisional_flags"] = PROVISIONAL_FLAG_VERSION
        return led, None
    for b in flagged:
        b["provisional"] = True
    ent = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "bars": [b["bar"] for b in flagged],
        "reason": "publish-time provisional flags did not exist when these bars were "
                  "written; each was appended on its own bar date (close-day panel still "
                  "gaining symbols), so each is treated as provisional until it settles",
    }
    led["migrations"] = (led.get("migrations") or []) + [ent]
    led["provisional_flags"] = PROVISIONAL_FLAG_VERSION
    return led, ent


def compute_marks(vol_target=CONFIG["vol_target"], carry_on=True):
    close, openp, amt, feats, score, cls, n_flip = build_inputs()
    px = close.reindex(columns=close.columns).ffill()
    op = openp.reindex(columns=close.columns)
    dates, rebal_days = date_grid(px, CONFIG["rebal"])
    carry, carry_note = (build_carry(dates) if carry_on else (None, "carry disabled"))
    fwd = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                  vol_target=vol_target, carry=carry)
    fwd.carry_note = carry_note
    marks = fwd.run(dates, rebal_days)
    return fwd, marks, dates, cls, n_flip


def _price_fp(px, bar, names):
    """Fingerprint of the closes this bar was marked on -- the ledger's own receipt.

    A reader who re-derives a bar and lands somewhere else can only ask "did the book
    compute wrongly, or did the panel move under it?" -- and until the ledger records the
    numbers it actually used, nothing on disk can tell those two apart (r1852 left a
    4.93e-06 identity deviation on 2026-11-18 that no reader could attribute). Storing the
    closes' digest makes the question answerable from the record: same digest + different
    nav = the arithmetic; different digest = the panel was revised after publication.
    Rounded to 6dp so a float tail cannot read as a revision.
    """
    if px is None or not names or bar not in px.index:
        return None
    try:
        vals = [float(px.at[bar, n]) for n in sorted(names)]
    except Exception:
        return None
    if not all(np.isfinite(v) for v in vals):
        return None
    payload = ",".join("%.6f" % v for v in vals)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()[:16]


def _indexed(marks, seed_bar, px=None):
    """Marks rebased so the seed bar is 1.0; drawdown measured from the seed peak."""
    out, base, peak = [], None, 1.0
    for d, m in marks:
        bar = str(d.date())
        if base is None:
            if bar != seed_bar:
                continue
            base = m["nav"]
        nav = m["nav"] / base
        peak = max(peak, nav)
        _held = sorted(m.get("held_names") or [])
        out.append({
            "bar": bar,
            "nav": round(nav, 10),
            "dd": round(nav / peak - 1.0, 6),
            "cash": round(m["cash"], 6),
            "carry": round(m.get("carry", 0.0), 10),
            "n_held": m["n_held"],
            "filled": m["filled"],
            "turn": m["turn"],
            # r1853: the closes this mark was computed on, so a later reader can separate
            # "the panel was revised" from "the book computed wrongly" (see _price_fp).
            "panel_fp": _price_fp(px, pd.Timestamp(bar), _held),
            "panel_fp_names": _held,
        })
    return out


def _engine_block(fwd):
    """Which return path and which cash leg produced these marks (re-read by a human)."""
    return {
        "book_return": "sum(w*r) over the actual (vol-targeted) weights",
        "cash_leg": getattr(fwd, "carry_note", "unknown"),
    }


def load_ledger():
    if not os.path.exists(LEDGER):
        return None
    with open(LEDGER, "r", encoding="utf-8") as f:
        return json.load(f)


def save_ledger(led, rosters=None):
    os.makedirs(OUT_DIR, exist_ok=True)
    # r1572: the promise and the receipt ride in the same file -- what the sheet says will
    # fill, and what the rows say filled -- so no caller can publish a stale pair.
    sync_fill_log(led, rosters)
    led["pending_fill_check"] = pending_fill_audit(led)
    led["fill_log_check"] = fill_log_audit(led)
    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(led, f, ensure_ascii=False, indent=1)


def _noop_stub(led, headed, day=None):
    """One liveness record per (day, last_bar) instead of one per poll.

    The leg now runs from the S6 chain every round, and a per-poll stub rewrote
    LEDGER.json on every call, so the file was permanently dirty even when the
    panel had not moved. Keeping one record per day preserves the liveness
    evidence and lets repeated no-op polls leave the file byte-identical.
    Returns True when a record was actually appended.
    """
    day = day or time.strftime("%Y-%m-%d")
    runs = list(led.get("runs") or [])
    last = runs[-1] if runs else None
    if (last and last.get("new_bars") == 0
            and last.get("last_bar") == headed.get("bar")
            and str(last.get("ts", ""))[:10] == day):
        return False
    # the stamp must be built from `day`, not from the wall clock: otherwise the
    # record we just wrote can never match the day we compare against, and the
    # one-per-day gate silently degrades back to one-per-poll.
    runs.append({"ts": "%sT%s" % (day, time.strftime("%H:%M:%S%z")),
                 "new_bars": 0, "last_bar": headed.get("bar")})
    led["runs"] = runs[-MAX_RUNS:]
    return True


def _fresh(fwd, dates, cls, n_flip, capital):
    return {
        "schema": SCHEMA,
        "config": dict(CONFIG),
        "engine": {
            "book_return": "sum(w*r) over the actual (vol-targeted) weights",
            "cash_leg": getattr(fwd, "carry_note", "unknown"),
        },
        "seed": None,
        "bars": [],
        "benchmark": None,
        "books": {},
        "book_in_force": None,
        "pending_fill": None,
        "status": "live",
        "drift": {"faces": [], "max_abs": 0.0, "checked_bars": 0},
        "rebases": [],
        "restatements": [],
        "unfreezes": [],
        "migrations": [],
        "provisional_flags": PROVISIONAL_FLAG_VERSION,
        "runs": [],
        "panel": _panel_block(cls, n_flip),
        "caveats": CAVEATS,
    }


def _books_after(fwd, seed_bar):
    """Forward-only: decisions published in the ledger start at the seed bar.

    The decision that produced the book in force at the seed bar predates it; it rides in
    `book_in_force` so the current holding is readable without dragging 80 historical
    decisions into a "forward" record.
    """
    return {k: v for k, v in fwd.books.items() if k >= seed_bar}


def seed(capital=1_000_000.0):
    fwd, marks, dates, cls, n_flip = compute_marks()
    last_bar = str(dates[-1].date())
    led = _fresh(fwd, dates, cls, n_flip, capital)
    led["seed"] = {
        "bar": last_bar,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "capital_cny": capital,
        "grid_index": len(dates) - 1,
        "bars_since_last_decision": (len(dates) - 1) % CONFIG["rebal"],
        "note": "marks are indexed to 1.0 at this bar; nothing before it is a track record",
    }
    led["bars"] = _indexed(marks, last_bar, fwd.px)
    # the seed bar is priced on the panel as it stands at seeding time; say so, so a later
    # settle-time restatement is a recorded promotion rather than a silent mark change
    for b in led["bars"]:
        b["provisional"] = (b["bar"] == last_bar)
    led["benchmark"] = _bench_with_book(led["bars"], dates, last_bar)
    led["books"] = _books_after(fwd, led["seed"]["bar"])
    led["book_in_force"] = fwd.last_decision
    led["pending_fill"] = pending_fill(fwd, dates, marks, capital,
                                     (led["bars"][-1] or {}).get("nav"))
    led["runs"] = [{"ts": led["seed"]["ts"], "new_bars": 0, "last_bar": last_bar, "first": True}]
    save_ledger(led, fwd.fill_rosters)
    bl = _bench_line(led)
    print("SEEDED %s nav=1.0 bars=%d names=%d status=live | %s" %
          (last_bar, len(led["bars"]), CONFIG["n_hold"], bl), flush=True)
    return 0


def _bench_with_book(book_bars, dates, base_bar):
    """The benchmark block, with each basket bar carrying the book's nav beside it."""
    bench = bench_block(dates, set(dates[::CONFIG["rebal"]]), base_bar)
    book = {b["bar"]: b["nav"] for b in book_bars}
    last_book = None
    for b in bench["bars"]:
        nav = book.get(b["bar"], last_book)
        last_book = nav
        b["book_nav"] = nav
        b["excess"] = None if nav is None else round(_excess(nav, b["nav"]), 10)
    tail = bench["bars"][-1] if bench["bars"] else None
    bench["latest"] = None if not tail else {
        "bar": tail["bar"],
        "book_nav": tail["book_nav"],
        "basket_nav": tail["nav"],
        "excess_pp": None if tail["excess"] is None else round(tail["excess"] * 100, 4),
    }
    return bench


def _bench_line(led):
    """One line a reader (or a轮报告) can quote: is the book ahead of the basket?"""
    latest = (led.get("benchmark") or {}).get("latest")
    if not latest or latest.get("excess_pp") is None:
        return "basket: unavailable (four span names missing from the panel)"
    return ("book %.5f vs 4-ETF basket %.5f -> excess %+.2fpp on %s" %
            (latest["book_nav"], latest["basket_nav"], latest["excess_pp"], latest["bar"]))


def run(rebase=False):
    led = load_ledger()
    if led is None:
        return seed()
    was_frozen = led.get("status") == "frozen"
    led, migrated = migrate_provisional(led)
    if migrated:
        print("MIGRATED provisional flags onto %s (%s)" %
              (",".join(migrated["bars"]), migrated["reason"]), flush=True)

    fwd, marks, dates, cls, n_flip = compute_marks()
    seed_bar = led["seed"]["bar"]
    fresh = {b["bar"]: b for b in _indexed(marks, seed_bar, fwd.px)}
    panel_last = str(dates[-1].date()) if dates else None
    # a bar past the last priceable repo bar is still filling (r1372)
    carry_last = carry_last_bar() if fwd.carry is not None else None
    settled, provisional = partition_settled(
        [b["bar"] for b in published_bars(led)], panel_last, carry_last)

    # drift gate: every published mark on a SETTLED bar must re-derive exactly. A bar
    # that was published while its panel was still filling and has since settled gets one
    # disclosed restatement instead (see restate_provisional); a bar still filling is not
    # asked the question at all, because its answer is not final yet.
    faces, restated, worst = [], [], 0.0
    withdrawn = []
    for b in led["bars"]:
        if b.get("withdrawn"):
            continue
        f = fresh.get(b["bar"])
        if f is None:
            # r1243: a provisional mark whose date the panel has stopped short of is not a
            # missing face to be re-derived -- the bar was never a session. Retire it once,
            # disclosed; anything else is a real missing face and still blocks if settled.
            if b.get("provisional") and panel_last and b["bar"] > panel_last:
                withdrawn.append(withdraw_provisional(led, b, panel_last))
            else:
                faces.append(b["bar"] + ":missing")
            continue
        d = abs(f["nav"] - b["nav"])
        if b.get("provisional") and b["bar"] in settled:
            # the panel for this date has stopped growing: promote the bar. A difference is
            # recorded as a restatement (both values kept); no difference just closes the
            # flag, so the bar is policed like every other settled bar from now on.
            if d > DRIFT_TOL:
                restated.append(restate_provisional(led, b, f, d, panel_last, fresh))
            else:
                b["provisional"] = False
                b["settled_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            continue
        if b["bar"] in provisional:
            continue
        worst = max(worst, d)
        if d > DRIFT_TOL:
            faces.append("%s:%.3e" % (b["bar"], d))
    if restated:
        # dd is a running peak over the published series, so it has to be rebuilt whenever
        # a mark in the middle of that series moves -- appending already does this for the
        # same reason.
        peak = 1.0
        for b in led["bars"]:
            peak = max(peak, b["nav"])
            b["dd"] = round(b["nav"] / peak - 1.0, 6)

    # the basket benchmark is regenerated every run for the same reason: a published
    # daily answer that stopped re-deriving must freeze the ledger, not be overwritten
    bench_all = bench_drift(led.get("benchmark"), _bench_with_book(led["bars"], dates, seed_bar))
    bench_faces, bench_prov = split_faces(bench_all, settled)
    faces_settled, faces_prov = split_faces(faces, settled)
    blocking = bool(faces_settled or bench_faces)
    # r1853: "the published mark no longer re-derives" has two causes, and the record can
    # now name which. The ledger stores the closes each bar was priced on (`panel_fp`), so
    # a digest that no longer matches the panel means the PANEL was revised after
    # publication; a matching digest with a moved nav is the book's own arithmetic. Before
    # this field existed every deviation had to be read as the second kind, and r1852 spent
    # a whole round proving a 4.93e-06 gap was neither.
    panel_moved, cause = {}, {}
    for b in published_bars(led):
        bar = b["bar"]
        f = fresh.get(bar) or {}
        rec_fp, now_fp = b.get("panel_fp"), f.get("panel_fp")
        if rec_fp and now_fp and rec_fp != now_fp:
            panel_moved[bar] = {
                "recorded": rec_fp, "now": now_fp,
                "nav_delta": abs(float(f.get("nav", 0.0)) - float(b.get("nav", 0.0))),
                "names": b.get("panel_fp_names") or [],
            }
            cause[bar] = "PANEL_MOVED_SINCE"
        elif rec_fp and now_fp:
            # a digest stamped after publication is a baseline, not a witness (same reading
            # the card face applies, so two readers cannot answer this differently)
            cause[bar] = ("FP_BASELINE_ONLY" if b.get("panel_fp_backfilled")
                          else "PANEL_SAME")
        else:
            cause[bar] = "NO_FP_LEGACY"
    legacy_at_publish = [b["bar"] for b in published_bars(led) if not b.get("panel_fp")]
    # r1853: bars published before the field existed get a BASELINE digest stamped from
    # today's panel, and say so. It cannot prove what the closes were on the day -- a panel
    # revised in between would read as unchanged -- but from this stamp forward it is a real
    # witness, which is exactly the question a reader will ask next round.
    _stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    for b in published_bars(led):
        if b.get("panel_fp"):
            continue
        f = fresh.get(b["bar"]) or {}
        if not f.get("panel_fp"):
            continue
        b["panel_fp"] = f["panel_fp"]
        b["panel_fp_names"] = f.get("panel_fp_names") or []
        b["panel_fp_backfilled"] = _stamp
    led["drift"] = {
        "faces": (faces_settled + faces_prov)[:20],
        "max_abs": worst,
        "checked_bars": len(published_bars(led)),
        "gate": "settled_bars_only",
        "settled_bars": settled[-10:],
        "provisional_bars": provisional,
        "carry_last_bar": carry_last,
        "settled_faces": faces_settled,
        "provisional_faces": faces_prov,
        "benchmark_settled_faces": bench_faces,
        "benchmark_provisional_faces": bench_prov,
        "restated_bars": [r["bar"] for r in restated],
        "withdrawn_bars": [r["bar"] for r in withdrawn],
        # r1853: which published bars were priced on closes the panel no longer carries
        # (names + old/new digest + the size of the nav the revision moved), which bars
        # this run could attribute at all, and which predate the fingerprint field.
        "panel_moved_bars": sorted(panel_moved),
        "panel_moved": panel_moved,
        "identity_cause": cause,
        "panel_fp_legacy_bars": legacy_at_publish,
        "panel_fp_backfilled_bars": [b["bar"] for b in published_bars(led)
                                     if b.get("panel_fp_backfilled")],
        "panel_fp_backfill_note": (
            "bars in panel_fp_legacy_bars were published before this field existed; each now "
            "carries a digest stamped from the panel as it stands (panel_fp_backfilled_bars). "
            "That stamp is a BASELINE, not a witness for the bar's own publication -- it can "
            "only report revisions from the stamp forward, and readers must not read its "
            "agreement as 'the closes never moved'"),
        "panel_fp_note": ("each bar records the digest of the closes it was marked on; a "
                          "digest that no longer matches the panel means the bar was "
                          "re-marked after publication, not mis-computed"),
    }
    if withdrawn:
        print("WITHDRAWN %s: published on a bar the coverage gate has since refused "
              "(panel ends %s) -> kept in the record, no longer re-derived"
              % (",".join(r["bar"] for r in withdrawn), panel_last), flush=True)
    if restated:
        print("RESTATED " + "; ".join(
            "%s nav %.10f -> %.10f (factor %.10f, %d later row(s) rescaled%s)"
            % (r["bar"], r["nav_published"], r["nav_settled"], r["nav_factor_applied"],
               r["later_rows_rescaled"],
               "" if r.get("chain_intact") is None else
               (" chain intact over %d bar(s)" % r["chain_checked_bars"]
                if r["chain_intact"] else " CHAIN BROKEN on %d bar(s)" % len(r["chain_breaks"])))
            for r in restated), flush=True)
    led["ledger_history"] = ledger_history(led)
    print(history_md(led["ledger_history"]), flush=True)

    new_bars = [f for f in _indexed(marks, seed_bar, fwd.px)
                if f["bar"] > led["bars"][-1]["bar"]]
    born = born_provisional([b["bar"] for b in published_bars(led)],
                            [nb["bar"] for nb in new_bars], panel_last, carry_last)
    for nb in new_bars:
        nb["provisional"] = nb["bar"] in born
    if blocking and not rebase:
        led["status"] = "frozen"
        save_ledger(led, fwd.fill_rosters)
        print("DRIFT %d settled faces (bench %d) max_abs=%.3e -> FROZEN (exit 3); "
              "inspect the panel for a revision before --rebase rewrites the history"
              % (len(faces_settled), len(bench_faces), worst), flush=True)
        return 3
    if blocking and rebase:
        rows = rebase_rows(led["bars"], faces_settled, fresh)
        led["rebases"].append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "n_faces": len(faces_settled), "n_bench_faces": len(bench_faces),
            "max_abs": worst, "sample": (faces_settled + bench_faces)[:10],
            # r1404: a rewrite that did not keep the value it replaced is unauditable
            "rows": rows,
        })
        led["bars"] = _indexed(marks, seed_bar, fwd.px)
        # the re-derived series already contains every bar, so nothing is left to append
        new_bars = []
        led["status"] = "live"
        print("REBASED %d settled faces (bench %d) max_abs=%.3e (logged in rebases)" %
              (len(faces_settled), len(bench_faces), worst), flush=True)
    elif was_frozen:
        # a freeze raised by a bar whose inputs were still arriving clears itself: nothing
        # published on a settled bar moved, so there is no history to adopt and no reason
        # to spend a rebase on one.
        led["unfreezes"] = (led.get("unfreezes") or []) + [{
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "reason": "no settled bar failed to re-derive; the freeze came from a "
                      "provisional bar (%s)" % ", ".join(provisional),
            "restated_bars": [r["bar"] for r in restated],
        }]
        led["status"] = "live"
        print("UNFROZEN no settled bar drifted (provisional=%s, restated=%s) -> live" %
              (",".join(provisional) or "none", ",".join(r["bar"] for r in restated) or "none"),
              flush=True)
    if faces_prov or bench_prov:
        print("PROVISIONAL drift on %s (%d faces, bench %d): panel for that date is still "
              "gaining symbols -- reported, not frozen, not rebased" %
              (",".join(provisional) or "none", len(faces_prov), len(bench_prov)), flush=True)

    if not new_bars:
        # r1243: the headline bar is the last one still being policed -- a withdrawn mark
        # (published on a bar the coverage gate refused) is in the record but is not "where
        # the book stands", so the no-op line must not name it as the ledger's head.
        _live = published_bars(led)
        headed = _live[-1] if _live else {}
        led["benchmark"] = _bench_with_book(led["bars"], dates, seed_bar)
        _attach_sig(led, significance(dates, marks, set(dates[::CONFIG["rebal"]]),
                                      len(led["bars"])))
        _sib = sibling_faces(headed.get("bar"))
        _lag = _sib.get("priced_face_lags_bare_sessions")
        # ASCII on purpose: this line is also printed to a console, and the earlier
        # pending_fill_line found that a UTF-8 glyph here kills the print on GBK.
        _extra = (" | priced panel behind bare face by %d session(s) (bare %s / priced %s)"
                  % (_lag, _sib.get("bare_face_tail"), _sib.get("priced_tail"))) if _lag else ""
        print("NO-OP last_bar=%s nav=%s (no new panel bars)%s | %s" %
              (headed.get("bar"), headed.get("nav"), _extra, _bench_line(led)), flush=True)
        print(_sig_line(led), flush=True)
        print(_power_line(led), flush=True)
        _noop_stub(led, headed)
        led["books"] = _books_after(fwd, led["seed"]["bar"])
        led["book_in_force"] = fwd.last_decision
        led["pending_fill"] = pending_fill(fwd, dates, marks,
                                       (led.get("seed") or {}).get("capital_cny"),
                                       (led["bars"][-1] or {}).get("nav"))
        led["engine"] = _engine_block(fwd)
        led["panel"] = _panel_block(cls, n_flip)
        # r1360: the caveats are DERIVED text (the vol-overlay sentence now quotes the measured
        # draw-tail share), so a no-op poll must still refresh them -- otherwise the ledger keeps
        # publishing the pre-measurement wording until the next bar happens to arrive, and the two
        # human faces disagree about what was measured. Numbers are untouched; the stub stays
        # byte-identical across repeated no-ops because this is the same constant each time.
        led["caveats"] = CAVEATS
        save_ledger(led, fwd.fill_rosters)
        return 0

    led["bars"].extend(new_bars)
    # peak must be re-derived across the whole published series after appending
    peak = 1.0
    for b in led["bars"]:
        peak = max(peak, b["nav"])
        b["dd"] = round(b["nav"] / peak - 1.0, 6)
    led["benchmark"] = _bench_with_book(led["bars"], dates, seed_bar)
    _attach_sig(led, significance(dates, marks, set(dates[::CONFIG["rebal"]]),
                                  len(led["bars"])))
    led["books"] = _books_after(fwd, led["seed"]["bar"])
    led["book_in_force"] = fwd.last_decision
    led["pending_fill"] = pending_fill(fwd, dates, marks,
                                    (led.get("seed") or {}).get("capital_cny"),
                                    (led["bars"][-1] or {}).get("nav"))
    led["engine"] = _engine_block(fwd)
    led["panel"] = _panel_block(cls, n_flip)
    led["status"] = "live"
    led["runs"] = (led.get("runs", []) + [{
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "new_bars": len(new_bars),
        "last_bar": new_bars[-1]["bar"]}])[-MAX_RUNS:]
    save_ledger(led, fwd.fill_rosters)
    tail = led["bars"][-1]
    print("APPENDED %d bars -> %s nav=%.4f dd=%.2f%% cash=%.0f%% | %s" %
          (len(new_bars), tail["bar"], tail["nav"], tail["dd"] * 100, tail["cash"] * 100,
           _bench_line(led)),
          flush=True)
    print(_sig_line(led), flush=True)
    print(_power_line(led), flush=True)
    return 0


def calibrate():
    """How much of the production CARD's number is the fill basis?

    etf_book_production.py reports the 12-name/8%-vol config on `open_to_open_equity`,
    which charges the fill at the OPEN of the same bar whose close produced the score.
    The ledger cannot use that (it would be a forward record with a one-bar lookahead), so
    it rides the honest next-open basis. This writes both curves' stats side by side: the
    gap is the price of honesty for this configuration, published rather than discovered
    later by someone comparing the card to the ledger.
    """
    close, openp, amt, feats, score, cls, n_flip = build_inputs()
    px = close.reindex(columns=close.columns).ffill()
    op = openp.reindex(columns=close.columns)
    dates, rebal_days = date_grid(px, CONFIG["rebal"])

    fwd = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                  vol_target=CONFIG["vol_target"])
    marks = fwd.run(dates, rebal_days)
    honest = pd.Series({d: m["nav"] for d, m in marks}).sort_index()
    card, turn_card = R.open_to_open_equity(close, openp, amt, score, CONFIG["rebal"],
                                            CONFIG["n_hold"], CONFIG["cost_per_side"],
                                            vol_target=CONFIG["vol_target"])

    def face(ser, turn):
        out = {"turnover_per_decision": round(float(turn), 3)}
        for lbl, sl in (("full", ser), ("is", ser[ser.index <= R.IS_END]),
                        ("oos", ser[ser.index > R.IS_END])):
            m = A.stats2(sl, lbl)
            out[lbl] = {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}
        return out

    h, c = face(honest, fwd.mean_turnover), face(card, turn_card)
    out = {
        "evidence_cutoff": str(honest.index[-1].date()),
        "generated_ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "config": dict(CONFIG),
        "honest_next_open": h,
        "card_open_to_open": c,
        "basis_delta_pp": {
            "full": round((c["full"]["cagr"] - h["full"]["cagr"]) * 100, 2),
            "is": round((c["is"]["cagr"] - h["is"]["cagr"]) * 100, 2),
            "oos": round((c["oos"]["cagr"] - h["oos"]["cagr"]) * 100, 2),
            "sharpe_full": round((c["full"]["sharpe"] or 0) - (h["full"]["sharpe"] or 0), 3),
        },
        "windows_shifted_bars": 1,
        "turnover_identical": abs(h["turnover_per_decision"] - c["turnover_per_decision"]) < 1e-12,
        "note": ("card_open_to_open charges the fill at the open of the bar whose close "
                 "produced the score (a one-bar lookahead) and therefore holds over a window "
                 "shifted by exactly one bar; honest_next_open is what the forward ledger "
                 "accrues. Turnover is identical on both, so this is a WINDOW ALIGNMENT "
                 "difference, not two portfolios: the sign of the gap is not alpha and must "
                 "not be read as one -- it says the headline is sensitive to which single "
                 "bar the holding period starts on."),
        "panel": _panel_block(cls, n_flip),
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "BASIS.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("BASIS honest full CAGR=%.2f%% SR=%.2f DD=%.1f%% | card full CAGR=%.2f%% SR=%.2f DD=%.1f%% "
          "| basis delta=%+.2fpp turnover_identical=%s" % (
              h["full"]["cagr"] * 100, h["full"]["sharpe"] or 0, h["full"]["maxdd"] * 100,
              c["full"]["cagr"] * 100, c["full"]["sharpe"] or 0, c["full"]["maxdd"] * 100,
              out["basis_delta_pp"]["full"], out["turnover_identical"]),
        flush=True)
    return 0


def _faces(ser, turn=None):
    out = {}
    if turn is not None:
        out["turnover_per_decision"] = round(float(turn), 3)
    for lbl, sl in (("full", ser), ("is", ser[ser.index <= R.IS_END]),
                    ("oos", ser[ser.index > R.IS_END])):
        m = A.stats2(sl, lbl)
        out[lbl] = {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}
    return out


def carry(fee_free=False):
    """Price the two things the r1267 ledger got wrong: the de-leverage and the cash leg.

    Three books, identical decisions:
      legacy_mean   pre-r1268 accrual: unweighted mean over names, cash at zero -- the defect
      fixed         sum(w*r) over the scaled weights, cash at zero
      fixed_carry   the same book with the un-invested fraction earning the repo ladder
    The research engine (etf_robust_pf.open_to_open_equity, vol target on) is the
    independent referee for `fixed`, so the fix is not graded by its own re-derivation.
    """
    close, openp, amt, feats, score, cls, n_flip = build_inputs()
    px = close.reindex(columns=close.columns).ffill()
    op = openp.reindex(columns=close.columns)
    dates, rebal_days = date_grid(px, CONFIG["rebal"])
    carry_ser, carry_note = build_carry(dates, fee_free=fee_free)

    def book(carry_on, legacy):
        f = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"],
                    CONFIG["cost_per_side"], vol_target=CONFIG["vol_target"],
                    carry=(carry_ser if carry_on else None), legacy_mean=legacy)
        marks = f.run(dates, rebal_days)
        return f, pd.Series({d: m["nav"] for d, m in marks}).sort_index(), marks

    f_leg, s_leg, _ = book(False, True)
    f_fix, s_fix, m_fix = book(False, False)
    f_car, s_car, m_car = book(True, False)
    eng, turn_eng = R.open_to_open_equity(close, openp, amt, score, CONFIG["rebal"],
                                          CONFIG["n_hold"], CONFIG["cost_per_side"],
                                          vol_target=CONFIG["vol_target"])

    common = eng.index.intersection(s_fix.index)
    referee = float((s_fix.loc[common] - eng.loc[common]).abs().max()) if len(common) else None
    cashes = [m["cash"] for _d, m in m_car]
    invested = [1.0 - c for c in cashes]
    yrs = (s_car.index[-1] - s_car.index[0]).days / 365.25
    up_cum = float(s_car.iloc[-1] / s_fix.iloc[-1] - 1.0)
    carry_bars = sum(1 for _d, m in m_car if m.get("carry", 0.0) > 0)

    out = {
        "evidence_cutoff": str(s_fix.index[-1].date()),
        "generated_ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "config": dict(CONFIG),
        "carry_note": carry_note,
        "books": {
            "legacy_mean": _faces(s_leg, f_leg.mean_turnover),
            "fixed": _faces(s_fix, f_fix.mean_turnover),
            "fixed_carry": _faces(s_car, f_car.mean_turnover),
        },
        "defect": {
            "what": ("pre-r1268 marks averaged the book's per-name returns unweighted, so a "
                     "vol-targeted book still moved the whole nav: the reported `cash` field "
                     "was de-levered while the return path was not"),
            "final_nav_legacy": round(float(s_leg.iloc[-1]), 6),
            "final_nav_fixed": round(float(s_fix.iloc[-1]), 6),
            "card_basis_gap_note": (
                "the open_to_open_equity curve sits on a basis shifted by one bar (it fills "
                "at the open of the bar whose close decided the book), so it is NOT an "
                "equality referee for a next-open accrual; the selftest instead pins "
                "r_scaled == s * r_unscaled against the engine-exact unscaled curve"),
            "card_basis_final_nav": round(float(eng.iloc[-1]), 6),
            "card_basis_bars": int(len(common)),
            "escape": "the r1267 equivalence leg compared with vol_target=None, where every weight is 1/12",
        },
        "cash_leg": {
            "mean_cash_share": round(float(np.mean(cashes)), 4),
            "mean_invested_share": round(float(np.mean(invested)), 4),
            "bars_with_carry": int(carry_bars),
            "bars_total": len(m_car),
            "carry_mean_annualised_pct": round(float(carry_ser.mean()) * 365.0 * 100, 4),
            "carry_ladder3_cagr_pct": round(REPO.cagr_pct(carry_ser, dates), 4),
            "cumulative_uplift_pct": round(up_cum * 100, 3),
            "annualised_uplift_pp": round(((1.0 + up_cum) ** (1.0 / yrs) - 1.0) * 100, 3),
            "fees": "waived" if fee_free else "charged",
        },
        "panel": _panel_block(cls, n_flip),
        "note": ("fixed_carry is the config the forward ledger now accrues. The uplift is "
                 "carry on money the vol target had already parked, not alpha."),
    }
    out["defect"]["cagr_pp_legacy_minus_fixed"] = round(
        (out["books"]["legacy_mean"]["full"]["cagr"] - out["books"]["fixed"]["full"]["cagr"]) * 100, 2)
    os.makedirs(OUT_DIR, exist_ok=True)
    name = "CARRY_fee_free.json" if fee_free else "CARRY.json"
    with open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    b = out["books"]
    print("CARRY fixed+cash CAGR=%.2f%% SR=%.2f DD=%.1f%% | fixed=%.2f%% | legacy=%.2f%% "
          "| cash=%.0f%% carry=%.2f%%/yr uplift=%+.2fpp/yr" % (
              b["fixed_carry"]["full"]["cagr"] * 100, b["fixed_carry"]["full"]["sharpe"] or 0,
              b["fixed_carry"]["full"]["maxdd"] * 100, b["fixed"]["full"]["cagr"] * 100,
              b["legacy_mean"]["full"]["cagr"] * 100,
              out["cash_leg"]["mean_cash_share"] * 100,
              out["cash_leg"]["carry_ladder3_cagr_pct"],
              out["cash_leg"]["annualised_uplift_pp"]), flush=True)
    return 0


def rebase_audit_face(write=True):
    """Write/print the rewrite audit: what the ledger overwrote, and what survived it."""
    led = load_ledger()
    if led is None:
        print("NO LEDGER -- nothing to audit", flush=True)
        return 0
    out = rebase_audit(led)
    out["evidence_cutoff"] = max((b["bar"] for b in published_bars(led)), default=None)
    if write:
        d = os.path.join(OUT_DIR, "rebase_audit")
        if not os.path.isdir(d):
            os.makedirs(d)
        with open(os.path.join(d, "latest.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    print("REBASE-AUDIT status=%s bars=%d rebases=%d rewritten=%d with_both_values=%d "
          "unrecoverable=%d restatements=%d withdrawn=%d"
          % (out["ledger_status"], out["published_bars"], out["n_rebases"],
             out["rewritten_bars_total"], out["bars_with_both_values_total"],
             len(out["unrecoverable_bars"]), len(out["restatements"]),
             len(out["withdrawn"])), flush=True)
    for rb in out["rebases"]:
        print("  %s: %d bar(s) %s | both values: %s | unrecorded: %d"
              % (rb["ts"], rb["n_faces"], ",".join(rb["bars"]),
                 ",".join(rb["bars_with_both_values"]) or "none",
                 rb["values_unrecorded"]), flush=True)
    print(out["verdict"], flush=True)
    # r1491: the audit is where an operator asks "did this ledger's history move?" -- so the
    # answer has to be on the same page as the rewrite count, not in a run log.
    print(history_md(out["ledger_history"]), flush=True)
    return 0


def selftest():
    ok = True

    def chk(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(("PASS " if cond else "FAIL ") + name + (" " + detail if detail else ""), flush=True)

    close, openp, amt, feats, score, cls, _ = build_inputs()
    px = close.reindex(columns=close.columns).ffill()
    op = openp.reindex(columns=close.columns)
    dates, rebal_days = date_grid(px, CONFIG["rebal"])

    # 1. gold standard: no vol target -> the accrual must equal run_next_open exactly
    ser, turn_eng, _ = E.run_next_open(close, openp, amt, feats, CONFIG["rebal"],
                                       CONFIG["n_hold"], CONFIG["cost_per_side"], score=score)
    f0 = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"])
    marks0 = f0.run(dates, rebal_days)
    mine = pd.Series({d: m["nav"] for d, m in marks0}).sort_index()
    common = ser.index.intersection(mine.index)
    diff = float((ser.loc[common] - mine.loc[common]).abs().max()) if len(common) else float("inf")
    chk("equivalence with run_next_open", diff < 1e-12 and len(common) == len(ser),
        "bars=%d maxdiff=%.2e" % (len(common), diff))
    chk("equivalence covers turnover", abs(f0.mean_turnover - turn_eng) < 1e-12,
        "%.6f vs %.6f" % (f0.mean_turnover, turn_eng))

    # 2. the mechanism must actually have run (a pair of flat 1.0 lines can "match")
    chk("mechanism traded", f0.n_fill > 10 and f0.mean_turnover > 0 and mine.std() > 0,
        "fills=%d turn=%.3f std=%.4f" % (f0.n_fill, f0.mean_turnover, mine.std()))

    # 3. no lookahead: every fill lands exactly one bar AFTER the bar that decided it,
    #    and a bar that decides a book is marked with the OLD book still in force
    f1 = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                 vol_target=CONFIG["vol_target"])
    marks1 = f1.run(dates, rebal_days)
    fill_idx = {i for i, (d, m) in enumerate(marks1) if m["filled"]}
    dec_idx = {i for i, d in enumerate(dates) if str(d.date()) in f1.books}
    lag_ok = fill_idx and fill_idx == {i + 1 for i in dec_idx if i + 1 < len(dates)}
    chk("fill lags its decision bar by exactly one", bool(lag_ok),
        "fills=%d decisions=%d" % (len(fill_idx), len(dec_idx)))
    chk("fills happen", len(fill_idx) > 10, "fills=%d" % len(fill_idx))

    # 4. vol target never levers up and cash stays inside [0, 1]
    scales = [b["scale"] for b in f1.books.values()]
    chk("vol target never levers up", scales and max(scales) <= 1.0 + 1e-12,
        "max_scale=%.6f min_scale=%.6f" % (max(scales), min(scales)))
    cashes = [m["cash"] for _, m in marks0]
    chk("cash in [0,1]", cashes and min(cashes) >= -1e-12 and max(cashes) <= 1.0 + 1e-12,
        "min=%.3f max=%.3f" % (min(cashes), max(cashes)))
    # 5. invested + cash == 1 on every mark of the vol-targeted run
    fwd_vt_marks = f1.run(dates, rebal_days)
    bad = [(d, m) for d, m in fwd_vt_marks if not (0.0 <= m["cash"] <= 1.0)]
    chk("vol-target book conserves capital", not bad, "bad=%d" % len(bad))

    # 6. rebasing: the last mark is 1.0 and every later nav divides by the same base
    last_bar = str(dates[-1].date())
    mid_bar = str(dates[-6].date())
    a = _indexed(fwd_vt_marks, mid_bar)
    b = _indexed(fwd_vt_marks, str(dates[-3].date()))
    ratio = []
    bmap = {x["bar"]: x["nav"] for x in b}
    for x in a:
        y = bmap.get(x["bar"])
        if y:
            ratio.append(x["nav"] / y)
    # r1372: compare the ratios at their own precision instead of rounding them to 9
    # decimals -- navs are published rounded to 1e-10, so a ratio sitting on a rounding
    # boundary split into 2 distinct values and failed a constant rescale that was exact
    # (a knife edge, not a finding).
    _mean = (sum(ratio) / len(ratio)) if ratio else 0.0
    _spread = (max(ratio) - min(ratio)) / abs(_mean) if ratio and _mean else 1.0
    chk("rebasing is a constant rescale", bool(ratio) and _spread < 1e-9,
        "n=%d rel_spread=%.2e" % (len(ratio), _spread))
    c = _indexed(fwd_vt_marks, last_bar)
    chk("seed bar is 1.0", c[0]["bar"] == last_bar and abs(c[0]["nav"] - 1.0) < 1e-12)

    # 7. drift gate fires on a doctored mark
    bars = _indexed(fwd_vt_marks, mid_bar)
    fresh = {x["bar"]: x for x in bars}
    doctored = dict(bars[1])
    doctored["nav"] = doctored["nav"] + 1e-6
    d = abs(fresh[doctored["bar"]]["nav"] - doctored["nav"])
    chk("drift gate fires on a doctored mark", d > DRIFT_TOL, "delta=%.2e" % d)

    # 7b. the settled-bar rule (r1366): a bar whose panel date is still gaining symbols is
    #     asked no question, an older one must reproduce. Both halves are asserted, because
    #     a partition that returned "everything provisional" would also pass a one-sided leg.
    bd = ["2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29"]
    st, pv = partition_settled(bd, "2026-10-30")
    chk("partition: only the newest published bar is provisional while the panel date is ahead",
        pv == ["2026-10-29"] and st == bd[:3], "settled=%s provisional=%s" % (st, pv))
    st2, pv2 = partition_settled(bd, "2026-10-29")
    chk("partition: a bar matching the newest panel date is provisional too",
        pv2 == ["2026-10-29"] and st2 == bd[:3], "settled=%s provisional=%s" % (st2, pv2))
    chk("partition: empty ledger has no settled bars", partition_settled([], "2026-10-30") == ([], []))
    # 7c. r1372: the cash leg has its own coverage. A bar past the last priceable repo bar
    #     rode a forward-filled rate, so it is still filling even when the price panel has
    #     moved on -- and its neighbours on the same side of that line stay settled, so the
    #     leg cannot pass by declaring everything provisional.
    st3, pv3 = partition_settled(bd, "2026-10-30", carry_last="2026-10-27")
    chk("partition: a bar past the repo panel's last bar is provisional, older bars are not",
        pv3 == ["2026-10-28", "2026-10-29"] and st3 == bd[:2],
        "settled=%s provisional=%s" % (st3, pv3))
    st4, pv4 = partition_settled(bd, "2026-10-30", carry_last="2026-10-29")
    chk("partition: carry coverage equal to the newest bar changes nothing",
        st4 == st and pv4 == pv, "settled=%s provisional=%s" % (st4, pv4))
    blk, prov = split_faces(["2026-10-28:5.064e-06", "2026-10-29:1.0e-07",
                             "2026-10-27:missing"], st)
    chk("faces: only provisional-bar drift is non-blocking",
        blk == ["2026-10-28:5.064e-06", "2026-10-27:missing"] and prov == ["2026-10-29:1.0e-07"],
        "blocking=%s provisional=%s" % (blk, prov))
    # the restatement is recorded, and the published value is recoverable from the record
    _led = {"restatements": []}
    _rec = {"bar": "2026-10-29", "nav": 1.1, "cash": 0.5, "provisional": True}
    _freshrec = {"nav": 1.100001, "cash": 0.61, "carry": 1e-5, "n_held": 5, "filled": 0,
                 "turn": 0.02}
    ent = restate_provisional(_led, _rec, _freshrec, 1e-6, "2026-10-30")
    # a ledger written before the flag existed must not turn its own legacy bar into a
    # settled-bar drift on the next run; the migration is one bar, logged, and self-disabling
    _old = {"bars": [{"bar": "2026-10-28", "nav": 1.0}, {"bar": "2026-10-29", "nav": 1.1}],
            "runs": [{"ts": "2026-10-29T00:20:00+0800", "last_bar": "2026-10-28"},
                     {"ts": "2026-10-29T15:52:25+0800", "last_bar": "2026-10-29"}]}
    _mig, _ent = migrate_provisional(_old)
    chk("legacy ledger: a bar appended on its own date is grandfathered, an older one is not",
        _mig["bars"][-1].get("provisional") is True
        and "provisional" not in _mig["bars"][0] and _ent["bars"] == ["2026-10-29"]
        and _mig["provisional_flags"] == PROVISIONAL_FLAG_VERSION, str(_ent))
    _mig2, _ent2 = migrate_provisional(_mig)
    chk("migration runs once, never again", _ent2 is None and len(_mig2["migrations"]) == 1)
    chk("restatement moves the mark, records both values, and clears the provisional flag",
        _rec["nav"] == 1.100001 and _rec["provisional"] is False
        and _led["restatements"][0]["nav_published"] == 1.1
        and abs(ent["delta"] - 1e-6) < 1e-15, str(ent))

    # 7d. r1491: a restatement in the MIDDLE of the chain is a move of the whole chain.
    #     Every later nav is a compounded product riding the restated bar, and the panel
    #     re-prices them all -- so lifting only bar i publishes a tail that no longer
    #     re-derives, and the drift gate then freezes on a restatement it had just accepted.
    #     Both halves are asserted: the tail moves by the published factor, and the moved
    #     chain is MEASURED against the engine's own re-derivation instead of trusted.
    _c0, _cnew = 1.010, 1.015
    _tail = [1.020, 1.030]
    _chled = {"restatements": [], "bars": [
        {"bar": "2026-11-03", "nav": 1.0, "dd": 0.0, "cash": 0.5},
        {"bar": "2026-11-04", "nav": _c0, "dd": -0.005, "cash": 0.4},
        {"bar": "2026-11-05", "nav": _tail[0], "dd": -0.002, "cash": 0.3},
        {"bar": "2026-11-06", "nav": _tail[1], "dd": 0.0, "cash": 0.3},
    ]}
    _fac = _cnew / _c0
    _fmap = {"2026-11-04": {"nav": _cnew},
             "2026-11-05": {"nav": round(_tail[0] * _fac, 10)},
             "2026-11-06": {"nav": round(_tail[1] * _fac, 10)}}
    _cent = restate_provisional(_chled, _chled["bars"][1], _fmap["2026-11-04"],
                                abs(_cnew - _c0), "2026-11-06", _fmap)
    chk("a mid-chain restatement moves every later nav by the published factor",
        _chled["bars"][2]["nav"] == round(_tail[0] * _fac, 10)
        and _chled["bars"][3]["nav"] == round(_tail[1] * _fac, 10)
        and _cent["later_rows_rescaled"] == 2
        and abs(_cent["nav_factor_applied"] - _fac) < 1e-12,
        "tail=%s factor=%.10f" % ([b["nav"] for b in _chled["bars"][2:]],
                                  _cent["nav_factor_applied"]))
    chk("the rescaled chain is checked against the panel, not trusted",
        _cent.get("chain_intact") is True and _cent.get("chain_checked_bars") == 2,
        str(_cent.get("chain_breaks")))
    _bled = {"restatements": [], "bars": [
        {"bar": "2026-11-03", "nav": 1.0},
        {"bar": "2026-11-04", "nav": _c0},
        {"bar": "2026-11-05", "nav": _tail[0]}]}
    _bmap = {"2026-11-04": {"nav": _cnew}, "2026-11-05": {"nav": 1.0400}}
    _bent = restate_provisional(_bled, _bled["bars"][1], _bmap["2026-11-04"],
                                abs(_cnew - _c0), "2026-11-06", _bmap)
    chk("a chain that does not match the panel is reported broken, with the bar named",
        _bent.get("chain_intact") is False
        and [r["bar"] for r in _bent["chain_breaks"]] == ["2026-11-05"],
        str(_bent.get("chain_breaks")))
    _wnled = {"restatements": [], "bars": [
        {"bar": "2026-11-03", "nav": 1.0},
        {"bar": "2026-11-04", "nav": _c0},
        {"bar": "2026-11-05", "nav": 1.02, "withdrawn": True}]}
    _wn = restate_provisional(_wnled, _wnled["bars"][1], {"nav": _cnew},
                              abs(_cnew - _c0), "2026-11-06")
    chk("a withdrawn row keeps its published value (inert, never scaled)",
        _wnled["bars"][2]["nav"] == 1.02 and _wn["later_rows_rescaled"] == 0, str(_wn))
    # r2865: a later row that was APPENDED after the panel settled already re-derives from
    # the settled chain -- scaling it moves a correct mark off the panel, and the chain
    # gate freezes on the drift the rescale itself made (2026-12-20: 4 settled rows at
    # 1.5e-6). The rescale decision is per row, taken from the fresh map.
    _kled = {"restatements": [], "bars": [
        {"bar": "2026-11-03", "nav": 1.0},
        {"bar": "2026-11-04", "nav": _c0},
        {"bar": "2026-11-05", "nav": 1.020320},
        {"bar": "2026-11-06", "nav": 1.040640}]}
    _kmap = {"2026-11-04": {"nav": _cnew},
             "2026-11-05": {"nav": 1.020320},
             "2026-11-06": {"nav": 1.040640}}
    _kent = restate_provisional(_kled, _kled["bars"][1], _kmap["2026-11-04"],
                                abs(_cnew - _c0), "2026-11-06", _kmap)
    chk("r2865: a later row already on the settled derivation is kept, not rescaled",
        _kled["bars"][2]["nav"] == 1.020320 and _kled["bars"][3]["nav"] == 1.040640
        and _kent["later_rows_rescaled"] == 0 and _kent["later_rows_kept"] == 2
        and _kent.get("chain_intact") is True,
        "tail=%s ent=%s" % ([b["nav"] for b in _kled["bars"][2:]], _kent))
    _mled = {"restatements": [], "bars": [
        {"bar": "2026-11-03", "nav": 1.0},
        {"bar": "2026-11-04", "nav": _c0},
        {"bar": "2026-11-05", "nav": _tail[0]},
        {"bar": "2026-11-06", "nav": 1.030}]}
    _mmap = {"2026-11-04": {"nav": _cnew},
             "2026-11-05": {"nav": round(_tail[0] * _fac, 10)},
             "2026-11-06": {"nav": 1.030}}
    _ment = restate_provisional(_mled, _mled["bars"][1], _mmap["2026-11-04"],
                                abs(_cnew - _c0), "2026-11-06", _mmap)
    chk("r2865: the two cases are decided per row (one rescaled, one kept)",
        _mled["bars"][2]["nav"] == round(_tail[0] * _fac, 10)
        and _mled["bars"][3]["nav"] == 1.030
        and _ment["later_rows_rescaled"] == 1 and _ment["later_rows_kept"] == 1
        and _ment.get("chain_intact") is True,
        str(_ment))
    _hist = ledger_history(_chled)
    chk("the history face lists a restated bar with its factor and rescale count",
        _hist["n_restated"] == 1 and _hist["restated_bars"][0]["on_row"] is True
        and _hist["restated_bars"][0]["later_rows_rescaled"] == 2
        and "restated after publication" in history_md(_hist),
        history_md(_hist))
    chk("a ledger with nothing restated says zero (verified, not blank)",
        ledger_history({"bars": [{"bar": "2026-11-04", "nav": 1.0}],
                        "restatements": []})["n_restated"] == 0
        and "none restated" in history_md(ledger_history(
            {"bars": [{"bar": "2026-11-04", "nav": 1.0}], "restatements": []})))
    _ored = {"bars": [{"bar": "2026-11-04", "nav": 1.01}],
             "restatements": [{"bar": "2026-11-04", "nav_published": 1.005,
                               "nav_settled": 1.01}]}
    _olh = ledger_history(_ored)
    chk("an entry whose row predates row-level stamping still reads as a restatement",
        _olh["n_restated"] == 1 and _olh["restated_bars"][0]["on_row"] is False
        and "predates" in history_md(_olh), history_md(_olh))

    # 7c. the other ending (r1243): a provisional mark whose date the panel has since STOPPED
    #     short of was never a session -- it is retired in the record, not deleted and not
    #     left asking to be re-derived forever. Both halves are asserted here too: the mark
    #     stays with its published value AND it leaves the partition, so the newest REAL bar
    #     can settle again (otherwise every later run calls that bar provisional as well).
    _wled = {"restatements": [], "bars": [
        {"bar": "2026-10-29", "nav": 1.01, "provisional": False},
        {"bar": "2026-10-30", "nav": 1.02, "provisional": False},
        {"bar": "2026-11-02", "nav": 1.021, "provisional": True}]}
    _went = withdraw_provisional(_wled, _wled["bars"][-1], "2026-10-30")
    _wpub = published_bars(_wled)
    _wst, _wpv = partition_settled([b["bar"] for b in _wpub], "2026-10-30")
    chk("a mark on a bar the panel refuses is withdrawn once, kept, and leaves the partition",
        _wled["bars"][-1].get("withdrawn") is True
        and _wled["bars"][-1]["nav"] == 1.021
        and _wled["bars"][-1].get("provisional") is False
        and _went["nav_published"] == 1.021 and _went["panel_last_date"] == "2026-10-30"
        and [b["bar"] for b in _wpub] == ["2026-10-29", "2026-10-30"]
        and _wpv == ["2026-10-30"] and _wst == ["2026-10-29"], str(_went))

    # 8. THE BUG CATCHER: with the vol target ON the accrual must still be the book's
    #    weighted return. r1267's equivalence leg ran with vol_target=None, where every
    #    weight is 1/12 and a weighted and an unweighted path coincide -- that is exactly
    #    why the defect below survived. The referee here is the engine-exact unscaled curve
    #    from leg 1 plus the scaling identity r_scaled = s * r_unscaled on non-fill bars
    #    (the picks do not depend on the scale, so both runs hold the same 12 names).
    #    NOTE: etf_robust_pf.open_to_open_equity can NOT referee this accrual -- it fills at
    #    the open of the bar whose close decided the book (a one-bar-shifted basis), which
    #    r1267's `calibrate` already priced as a different window, not a different book.
    f2 = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                 vol_target=CONFIG["vol_target"])
    vtm = f2.run(dates, rebal_days)
    vt_mine = pd.Series({d: m["nav"] for d, m in vtm}).sort_index()
    un = pd.Series({d: m["nav"] for d, m in marks0}).sort_index()
    rs = vt_mine.pct_change()
    ru = un.pct_change()
    cashmap = {d: m["cash"] for d, m in vtm}
    fillbars = {d for d, m in vtm if m["filled"]}
    worst = (0.0, None)
    for i, d in enumerate(vt_mine.index):
        if i == 0 or d in fillbars:
            continue
        s_i = 1.0 - cashmap[d]
        delta = abs(rs.iloc[i] - s_i * ru.iloc[i])
        if delta > worst[0]:
            worst = (delta, str(d.date()))
    chk("scaled book moves s x the engine-exact book", worst[0] < 1e-12,
        "worst=%.2e at %s over %d non-fill bars" %
        (worst[0], worst[1], len(rs) - 1 - len(fillbars)))
    chk("vol target actually de-levered", 0.0 < min(b["scale"] for b in f2.books.values()) < 1.0,
        "min_scale=%.4f" % min(b["scale"] for b in f2.books.values()))

    # 9. the defect is reproducible as a ruler (unweighted mean must diverge from the engine)
    f3 = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                 vol_target=CONFIG["vol_target"], legacy_mean=True)
    leg_ser = pd.Series({d: m["nav"] for d, m in f3.run(dates, rebal_days)}).sort_index()
    d3 = float((leg_ser - un).abs().max())
    rl = leg_ser.pct_change()
    worst_l = max(abs(rl.iloc[i] - ru.iloc[i]) for i, d in enumerate(leg_ser.index)
                  if i and d not in fillbars)
    chk("legacy_mean ignores the scale (defect, reproduced as a ruler)",
        worst_l < 1e-15 and leg_ser.iloc[-1] / vt_mine.iloc[-1] > 1.10,
        "worst_bar_delta=%.2e vs_unscaled=%.4f vs_fixed=%.4f" %
        (worst_l, leg_ser.iloc[-1] / un.iloc[-1], leg_ser.iloc[-1] / vt_mine.iloc[-1]))

    # 10. carry raises the book, is plausible in size, and never touches a fully invested bar
    carry_ser, _note = build_carry(pd.DatetimeIndex(dates))
    chk("carry series present", carry_ser is not None and len(carry_ser) == len(dates),
        "bars=%d" % (0 if carry_ser is None else len(carry_ser)))
    if carry_ser is not None:
        chk("carry rate plausible", 1e-6 < float(carry_ser.mean()) < 2e-4,
            "mean_daily=%.3e -> %.2f%%/yr" % (carry_ser.mean(), carry_ser.mean() * 365 * 100))
        flat = pd.Series(0.0, index=pd.DatetimeIndex(dates))
        f4 = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                     vol_target=CONFIG["vol_target"], carry=flat)
        s4 = pd.Series({d: m["nav"] for d, m in f4.run(dates, rebal_days)}).sort_index()
        chk("zero carry is an exact identity", float((s4 - vt_mine).abs().max()) < 1e-15,
            "maxabs=%.2e" % float((s4 - vt_mine).abs().max()))
        f5 = Forward(px, op, score, CONFIG["n_hold"], CONFIG["rebal"], CONFIG["cost_per_side"],
                     vol_target=CONFIG["vol_target"], carry=carry_ser)
        s5 = pd.Series({d: m["nav"] for d, m in f5.run(dates, rebal_days)}).sort_index()
        up = float(s5.iloc[-1] / vt_mine.iloc[-1] - 1.0)
        chk("carry lifts the book in a plausible band", 0.005 < up < 0.15,
            "cumulative=%+.2f%% final=%.4f" % (up * 100, s5.iloc[-1]))
        # carry must ride cash only: a fully invested bar's mark carries zero
        marks5 = f5.run(dates, rebal_days)
        first_bar = marks5[0][0]
        bad = [(d, m) for d, m in marks5 if d != first_bar
               and (m["cash_start"] <= 1e-12) != (abs(m.get("carry", 0.0)) <= 0)]
        chk("carry rides start-of-bar cash only", not bad, "bad=%d" % len(bad))

    # (r1404) a bar published while the CASH leg is still filling must be born provisional,
    # or the only escape the gate offers when the ladder refills is --rebase.
    pub = ["2026-10-23", "2026-10-26"]
    two = ["2026-10-28", "2026-10-29"]
    chk("bars published while the ladder is behind are all born provisional",
        born_provisional(pub, two, "2026-11-06", "2026-10-27") == {"2026-10-28", "2026-10-29"},
        "carry_last 2026-10-27 < both new bars")
    chk("a new bar the ladder can already price is born settled",
        born_provisional(pub, two, "2026-11-06", "2026-10-29") == {"2026-10-29"},
        "the same two bars once the ladder reaches 2026-10-29 (only the newest is filling)")
    chk("the panel's own newest day is born provisional without a cash leg",
        born_provisional(pub, two, "2026-10-28", None) == {"2026-10-28", "2026-10-29"},
        "price panel ends inside the new bars")
    chk("no cash leg -> the price rule alone answers",
        born_provisional(pub, two, "2026-11-06", None) == {"2026-10-29"},
        "only the newest bar is still filling")
    chk("born-provisional is the same rule the gate settles with",
        born_provisional(pub, two, "2026-11-06", "2026-10-27")
        == {b for b in partition_settled(pub + two, "2026-11-06", "2026-10-27")[1]},
        "one splitter, two questions")

    # (r1404) a rewrite must keep the value it replaced, or the record cannot be audited
    _rbpub = [{"bar": "2026-11-05", "nav": 1.012856, "provisional": True}]
    _rbfresh = {"2026-11-05": {"nav": 1.0140182}}
    _rows = rebase_rows(_rbpub, ["2026-11-05:1.162e-06"], _rbfresh)
    chk("a rewrite keeps both the published and the settled value",
        len(_rows) == 1 and _rows[0]["nav_published"] == 1.012856
        and _rows[0]["nav_settled"] == 1.0140182
        and abs(_rows[0]["delta"] - 1.1622e-03) < 1e-9,
        str(_rows))
    chk("a rewrite row says whether the bar had been published as filling",
        _rows and _rows[0]["was_provisional"] is True)
    chk("a face whose bar has no fresh mark yields no row (never invents a value)",
        rebase_rows(_rbpub, ["2026-11-05:missing", "2026-10-23:1e-07"], {}) == [],
        "the fresh side carries neither bar, so no value can be printed for either")
    _rbled = {"bars": [{"bar": "2026-11-05", "nav": 1.0}],
              "rebases": [{"ts": "2026-11-07T11:18:01+0800", "n_faces": 1, "max_abs": 1.16e-06,
                           "sample": ["2026-11-05:1.162e-06"], "rows": _rows},
                          {"ts": "2026-11-05T20:41:45+0800", "n_faces": 1, "max_abs": 1.66e-07,
                           "sample": ["2026-10-30:1.664e-07"]}],
              "restatements": [{"bar": "2026-11-03", "nav_published": 1.0, "nav_settled": 1.01},
                               {"bar": "2026-11-02", "type": "withdrawn"}]}
    _aud = rebase_audit(_rbled)
    chk("the audit counts a rewrite with rows as auditable",
        _aud["bars_with_both_values_total"] == 1 and _aud["rewritten_bars_total"] == 2,
        str(_aud["rewritten_bars_total"]))
    chk("the audit names every rewrite that lost its before-value",
        [x["bar"] for x in _aud["unrecoverable_bars"]] == ["2026-10-30"]
        and "1 rewritten bar" in _aud["verdict"], _aud["verdict"])
    chk("the audit separates restatements (both values) from withdrawals",
        len(_aud["restatements"]) == 1 and len(_aud["withdrawn"]) == 1)

    # (r1276) a repeated poll must not rewrite the ledger file
    led_f = {"runs": [], "bars": [{"bar": "2026-10-23", "nav": 1.0}]}
    chk("no-op stub", _noop_stub(led_f, {"bar": "2026-10-23"}, day="2026-10-26") is True,
        "first poll of a day records one liveness stub")
    _before = json.dumps(led_f, sort_keys=True)
    chk("no-op stub quiet", _noop_stub(led_f, {"bar": "2026-10-23"},
                                       day="2026-10-26") is False,
        "second poll on the same day records nothing")
    chk("no-op stub stable", json.dumps(led_f, sort_keys=True) == _before,
        "so the ledger stays byte-identical across repeated no-ops (n=%d)"
        % len(led_f["runs"]))
    chk("no-op stub daily", _noop_stub(led_f, {"bar": "2026-10-23"},
                                       day="2026-10-27") is True,
        "a new day records again, so liveness evidence is never lost")

    # --- basket benchmark (r1313): the daily form of "are we beating buy-and-hold?" -----
    mid_bar = str(dates[-6].date())
    bench = bench_block(dates, rebal_days, mid_bar)
    span_codes = [code for _k, code, _l in S.SPAN]
    chk("basket keys come from the spanning study", bench["keys"] == span_codes,
        "keys=%s" % ",".join(bench["keys"]))
    navs = [b["nav"] for b in bench["bars"]]
    chk("basket is rebased to 1.0 at the base bar",
        bench["bars"][0]["bar"] == mid_bar and abs(navs[0] - 1.0) < 1e-12,
        "first=%s nav=%.10f" % (bench["bars"][0]["bar"], navs[0]))
    # a flat 1.0 line would satisfy every identity above -- prove the arm actually ran
    chk("basket actually moved", max(navs) - min(navs) > 1e-4 and bench["decisions"] > 5,
        "range=%.4f decisions=%d" % (max(navs) - min(navs), bench["decisions"]))
    chk("basket nav stays positive and finite", all(np.isfinite(v) and v > 0 for v in navs),
        "n=%d min=%.4f" % (len(navs), min(navs)))
    # the excess must be a ratio (a difference would read 0.03 where the honest number is
    # 0.0294) -- pin it on a hand-checkable pair rather than on the live series
    ex = _excess(1.05, 1.02)
    chk("excess is measured against the basket, not subtracted",
        abs(ex - (1.05 / 1.02 - 1.0)) < 1e-15 and abs(ex - 0.03) > 1e-4,
        "excess=%.6f vs naive difference 0.03" % ex)
    # a published basket bar that stops re-deriving must freeze the ledger the same way
    doctored = json.loads(json.dumps(bench))
    doctored["bars"][1]["nav"] = doctored["bars"][1]["nav"] + 1e-6
    chk("basket drift gate fires on a doctored bar",
        len(bench_drift(doctored, bench)) == 1, "faces=%d" % len(bench_drift(doctored, bench)))
    chk("basket drift gate is quiet on an identical block", bench_drift(bench, bench) == [],
        "re-derivation is deterministic")
    # r1585: this leg used to require the cost sweep to be an EXACT identity, which can only
    # hold while the published window contains no fill -- it went red by itself on 2026-11-12
    # when a rebalance (10-15) fell inside it, not because anything about the basis changed.
    # The basket does pay `cost x turnover` at each fill, exactly like the book; the honest
    # assertions are that the sweep only moves at a fill, never helps, and that its size is
    # the block's own published friction rather than something larger.
    b_free = bench_block(dates, rebal_days, mid_bar, cost=0.0)
    fr = bench["rebalance_friction"]
    moved = [(a["bar"], float(a["nav"]) - float(b["nav"]))
             for a, b in zip(b_free["bars"], bench["bars"])
             if abs(float(a["nav"]) - float(b["nav"])) > 1e-12]
    bars_pub = [b["bar"] for b in bench["bars"]]
    pos = {bar: i for i, bar in enumerate(bars_pub)}
    rebals = {str(d.date()) for d in rebal_days}
    first_reb = next((i for i, bar in enumerate(bars_pub) if bar in rebals), None)
    # r1642: the cost sweep is a permanent level shift, not a one-bar spike -- the fee is
    # paid at the fill and every later bar inherits the smaller book. The old leg demanded
    # that EVERY moved bar sit immediately after a decision day, which is only true when the
    # window ends one bar after the fill; with six bars and a fill on the fourth it read
    # "moved=2 first_rebalance_in_window=3" and went red on a correct series (2026-11-13).
    # The honest shape of "only moves at a fill" is: nothing before the fill, the first
    # moved bar is the bar AFTER the decision day, and nothing appears later than that.
    first_move = min((pos[bar] for bar, _ in moved), default=None)
    starts_at_fill = (first_move is not None and first_reb is not None
                      and first_move > first_reb and bars_pub[first_move - 1] in rebals
                      and all(pos[bar] >= first_move for bar, _ in moved))
    free_nav_by_bar = {b["bar"]: float(b["nav"] or 0.0) for b in b_free["bars"]}
    n_fill_win = sum(1 for b in bench["bars"] if b.get("filled"))
    chk("basket turnover: a cost sweep moves only on the fill that follows a rebalance",
        (not moved and (first_reb is None or first_reb >= len(bars_pub) - 1))
        or starts_at_fill,
        "moved=%d first_move=%s first_rebalance_in_window=%s last_index=%d"
        % (len(moved), first_move, first_reb, len(bars_pub) - 1))
    # r2722: this leg used to annualise the window's drag over `bars/250` years and compare
    # it with the block's own 12.2 fills/yr -- on a 6-bar window holding one fill that
    # ratio is 20/6 = 3.33 by construction, so it measured the window's fill density and
    # went red on a correct series (realized 5.97 vs published 1.78 bp/yr, 2026-12-10).
    # The honest identity is per fill: the level shift it books cannot exceed
    # cost x turnover of the fills inside the window.
    # The two arms ride the same returns after the fill, so the level gap on any later bar
    # is cost x turnover x THAT bar's own free nav. Dividing that gap by a later, lower
    # final nav read +1.5% on a correct series (2026-12-11: 0.1455bp vs 0.1433bp cap) --
    # a ruler mismatch, not a second charge. Measure each bar against itself.
    drag_frac = max([abs(d) / (free_nav_by_bar.get(bar) or 1.0) for bar, d in moved]
                    or [0.0])
    win_turn = sum(float(b.get("turn") or 0.0) for b in bench["bars"])
    cap_frac = float(CONFIG["cost_per_side"]) * win_turn
    # the gap is measured against the free arm, so it is c itself; the tolerance only
    # admits floating-point noise, not a second charge.
    chk("basket turnover: the drag it books is its own published friction, never larger",
        all(d >= -1e-12 for _, d in moved)
        and drag_frac <= cap_frac * (1.0 + 1e-4) + 1e-12,
        "realized=%.4fbp of nav cap=%.4fbp (cost=%.1fbp x window_turn=%.6f x fills=%d)"
        % (drag_frac * 1e4, cap_frac * 1e4, float(CONFIG["cost_per_side"]) * 1e4,
           win_turn, n_fill_win))
    # negative control (r2722): the same gate has to reject a double charge, or it is a
    # ceiling that cannot bite.
    if n_fill_win <= 0:
        chk("basket turnover: the gate rejects a double charge (negative control)",
            True, "window holds no fill -- nothing to double")
    else:
        b_x2 = bench_block(dates, rebal_days, mid_bar,
                           cost=2.0 * float(CONFIG["cost_per_side"]))
        drag_x2 = 0.0
        for a, b in zip(b_free["bars"], b_x2["bars"]):
            drag_x2 = max(drag_x2, float(a["nav"]) - float(b["nav"]))
        drag_x2_frac = drag_x2 / float(b_x2["bars"][-1]["nav"] or 1.0)
        chk("basket turnover: the gate rejects a double charge (negative control)",
            drag_x2_frac > cap_frac * (1.0 + 1e-6) + 1e-12,
            "double-charge drag=%.4fbp vs cap=%.4fbp" % (drag_x2_frac * 1e4, cap_frac * 1e4))
    # the book's nav must ride the same bar list as the basket, or the gap is a calendar
    led_b = {"bars": _indexed(marks0, mid_bar)}
    wired = _bench_with_book(led_b["bars"], dates, mid_bar)
    chk("book and basket share one bar list",
        [b["bar"] for b in wired["bars"]] == [b["bar"] for b in led_b["bars"]],
        "bars=%d" % len(wired["bars"]))
    chk("excess is published per bar and as a latest line",
        wired["latest"] is not None and wired["latest"].get("excess_pp") is not None
        and all("excess" in b for b in wired["bars"]),
        "latest=%s" % json.dumps(wired["latest"]))

    # --- significance: the noise floor a spread has to clear (r1314) --------------
    sig = significance(dates, marks0, set(dates[::CONFIG["rebal"]]), 3)
    chk("the significance floor is measured off the parent series, not the published prefix",
        sig.get("available") and sig["bars_used"] > 100 and sig["published_bars"] == 3,
        "bars_used=%s published=%s" % (sig.get("bars_used"), sig.get("published_bars")))
    sd = (sig["daily_vol_pct"] / 100.0) if sig.get("available") else 0.0
    chk("the published band is the 95% identity at the bar count it was measured over",
        sig.get("available") and abs(sig["noise_band_pp_at_published"] -
                                     1.96 * sd * np.sqrt(3) * 100) < 5e-3,
        "band=%.3fpp" % (sig.get("noise_band_pp_at_published") or float("nan")))
    b = sig.get("noise_band_pp") or {}
    chk("the band shrinks as sqrt(bars), not faster",
        b.get("3y") and b.get("3m") and
        abs((b["3y"] / b["3m"]) / np.sqrt(732.0 / 60.0) - 1.0) < 1e-3,
        "3y/3m=%.3f vs sqrt(12.2)=%.3f" % (b.get("3y", 0) / b["3m"], np.sqrt(732 / 60.0))
        if b.get("3m") else "no band")
    need = sig.get("bars_needed_for_edge") or {}
    tres = []
    for lbl, n in need.items():
        e = float(lbl.replace("pp/yr", "")) / 100.0
        tres.append(T_CRIT * BARS_PER_YEAR * sd / (np.sqrt(n) * e))
    chk("bars_needed is the t=2 identity, and it rounds up not down",
        len(tres) == len(SIG_EDGES) and all(0.999 <= t < 1.02 for t in tres),
        "t=%s" % ",".join("%.4f" % t for t in tres))
    det = sig.get("min_detectable_edge_pp") or {}
    chk("the inverted reading is the same identity solved for edge, not a new fit",
        det.get("1y") and abs(det["1y"] / 100 - T_CRIT * BARS_PER_YEAR * sd / np.sqrt(244)) < 1e-2,
        "1y=%.1fpp/yr" % (det.get("1y") or 0))
    led_real = load_ledger() or {}
    spread = ((led_real.get("benchmark") or {}).get("latest") or {}).get("excess_pp")
    band_pub = ((led_real.get("benchmark") or {}).get("significance") or {}).get(
        "noise_band_pp_at_published")
    chk("the published line carries the floor beside the spread, not the spread alone",
        spread is None or (band_pub is not None and abs(spread) < band_pub
                           and "band" in _sig_line(led_real) and
                           ("%.2fpp" % band_pub) in _sig_line(led_real)),
        "spread=%s band=%s" % (spread, band_pub))
    chk("a shorter-than-two-bar excess series publishes unavailable, not a zero-width band",
        significance(dates, marks0, set(dates[::CONFIG["rebal"]]), 3)["available"] is True
        and significance(dates, marks0[-1:], set(dates[::CONFIG["rebal"]]), 1)
        .get("available") is False,
        "guard leg")

    # The reverse question (r1316). Three legs: the horizon table is the power
    # identity, the candidate years are priced off the studies' own published alpha
    # (not typed here), and a missing study is omitted rather than filled in.
    pw = sig.get("power") or {}
    mde = pw.get("min_detectable_edge_pp") or {}
    chk("the horizon table is the 80%-power identity and shrinks as sqrt(horizon)",
        pw.get("available") and mde.get("1y")
        and abs(mde["1y"] / 100 - POWER_Z * sd * np.sqrt(BARS_PER_YEAR)) < 1e-4
        and mde["1y"] > mde["2y"] > mde["3y"]
        and abs(mde["1y"] / mde["2y"] - np.sqrt(2.0)) < 0.01,
        "1y=%.1f 2y=%.1f 3y=%.1f" % (mde.get("1y", 0), mde.get("2y", 0), mde.get("3y", 0)))
    src = pw.get("candidate_sources") or {}
    yrs = pw.get("years_for_80pct_power") or {}
    pre = src.get("pre-2020 measured alpha (single arm)") or {}
    chk("the candidate years are priced off the study's own published alpha",
        pre.get("edge_pp_per_year")
        and abs(yrs.get("pre-2020 measured alpha (single arm)", 0)
                - (POWER_Z * pw["annual_vol_pct"] / 100
                   / (pre["edge_pp_per_year"] / 100)) ** 2) < 0.15,
        "edge=%spp/yr years=%s" % (pre.get("edge_pp_per_year"),
                                   yrs.get("pre-2020 measured alpha (single arm)")))
    nofile = power_table(sd, candidates=(("missing study", "results/nope.json",
                                         ("a", "b")),), root=PATHS.root)
    chk("a study that is not on disk is omitted with its reason, not filled in",
        nofile["available"] and not nofile["years_for_80pct_power"]
        and (nofile["candidate_sources"].get("missing study") or {}).get("omitted"),
        str(nofile["candidate_sources"].get("missing study")))

    # 5. the panel stamp gate (r1249): a check that re-derives from its own rows is green on
    #    any panel, so the gate has to be asked a question the rows cannot answer -- is this
    #    still the panel the face measured? Injected stamps keep the legs offline.
    _doc_old = {"panel": {"digest": "aaaa1111"}}
    _doc_cur = {"panel": {"digest": "bbbb2222"}}
    _doc_bare = {"panel": {}}
    _live = {"digest": "bbbb2222"}
    chk("stamp gate: the face that priced the live panel passes",
        check_panel_stamp(_doc_cur, stamp=_live) == 0)
    chk("stamp gate: a face left on an older panel is STALE (rc 2, not a verdict failure)",
        check_panel_stamp(_doc_old, stamp=_live) == 2)
    chk("stamp gate: a face with no stamp cannot say which panel it measured",
        check_panel_stamp(_doc_bare, stamp=_live) == 2)
    chk("stamp gate: an unreadable current panel is unknown, not moved",
        check_panel_stamp(_doc_old, stamp={"digest": None}) == 0)
    _absent = os.path.join(PATHS.results_dir, "_selftest_absent_face.json")
    chk("stamp gate: an absent face asks for its rebuild instead of dying in the runner",
        check_face_inputs(_absent, label="selftest") == (None, 2),
        "the chain reads the leg's words, not its traceback (r1241)")

    # 6. pending fill (r1571): a book decided at a close fills at the NEXT open, and until
    #    then the bar row it decided on still describes the book held during that bar.
    #    Measured 2026-11-11: book_in_force k=0.9094 beside a row whose cash is 0.2992.
    class _F:                                    # the two engine attributes this reads
        pass

    _days = [pd.Timestamp(x) for x in ("2026-11-09", "2026-11-10", "2026-11-11")]
    _held = {"A": 0.7008 / 2, "B": 0.7008 / 2}
    _new = {"C": 0.9094 / 2, "D": 0.9094 / 2}
    _f = _F()
    _f.pending = (_new, 1.2598)
    _f.held = dict(_held)
    _f.last_decision = {"bar": "2026-11-11", "scale": 0.9094, "names": ["C", "D"],
                        "turnover": 1.2598}
    _mk = [(_days[2], {"nav": 1.0160407434})]
    _pf = pending_fill(_f, _days, _mk)
    chk("pending fill: the fill lands on the bar AFTER the decision bar",
        _pf["decided_bar"] == "2026-11-11" and _pf["fills_at_bar"] is None,
        "panel ends on the decision bar -> no date to claim: %s" % _pf["fills_at_bar"])
    _pf2 = pending_fill(_f, _days + [pd.Timestamp("2026-11-12")], _mk)
    chk("pending fill: with the next bar on the panel the fill is dated to it",
        _pf2["fills_at_bar"] == "2026-11-12", str(_pf2["fills_at_bar"]))
    chk("pending fill: the row's cash belongs to the held book, and both are printed",
        abs(_pf2["held_cash"] - 0.2992) < 5e-5 and abs(_pf2["pending_scale"] - 0.9094) < 5e-5,
        "held_cash=%.6f pending=%.6f" % (_pf2["held_cash"], _pf2["pending_scale"]))
    chk("pending fill: names in/out is the symmetric difference, not a count",
        _pf2["names_added"] == ["C", "D"] and _pf2["names_dropped"] == ["A", "B"],
        "%s / %s" % (_pf2["names_added"], _pf2["names_dropped"]))
    _pf3 = pending_fill(_f, _days + [pd.Timestamp("2026-11-12")], _mk, capital=1_000_000.0)
    chk("pending fill: the cost is turnover x per-side x nav x capital (money, not an index)",
        abs(_pf3["cost_cny"] - round(1.2598 * CONFIG["cost_per_side"] * 1.0160407434
                                     * 1_000_000.0, 2)) < 20.0
        and abs(_pf3["cost_bp_of_nav"] - 12.6) < 0.01,
        "cost=%s bp=%s" % (_pf3["cost_cny"], _pf3["cost_bp_of_nav"]))
    chk("pending fill: with no capital stated the money figure is absent, not zero",
        _pf2["cost_cny"] is None and _pf2["cost_bp_of_nav"] > 0)
    # measured 2026-11-12: costing off the raw mark (cumulative from the panel's first
    # bar, 1.8233) instead of the published bar (re-indexed to 1.0 at the seed bar,
    # 1.0160) overstated the fill by 80% -- CNY 2,297 for a CNY 1,280 trade.
    chk("pending fill: a stated nav beats the raw mark (money is costed on the published bar)",
        abs(pending_fill(_f, _days, [(_days[2], {"nav": 1.9})], capital=1_000_000.0,
                         nav=1.0)["cost_cny"] - 1259.772) < 0.5)
    chk("pending fill: no pending book is published as None, not as a stale record",
        pending_fill(_F(), _days, _mk) is None)
    _f2 = _F()
    _f2.pending = None
    chk("pending fill: the sentence says there is nothing pending instead of going blank",
        "没有待成交" in pending_fill_line(None))
    _sent = pending_fill_line(_pf3)
    chk("pending fill: the sentence carries the date, both exposures and the money",
        "2026-11-12" in _sent and "0.9094" in _sent and "29.9%" in _sent and "CNY" in _sent,
        _sent)
    # r1584: the sheet told the reader to trade on 2026-11-12 while the same page said the
    # fill had "no date yet". The calendar carries that date; printing it is not a forecast.
    _cal = ["2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13"]
    _fla = dict(_pf3, fills_at_bar=None)
    _due = pending_fill_line(_fla, _cal, "2026-11-12")
    _fut = pending_fill_line(_fla, _cal, "2026-11-10")
    chk("pending fill: the fill day is printed from the calendar even before its bar lands",
        "2026-11-12" in _fut and "还没到日子" not in _fut, _fut)
    chk("pending fill: on the fill day the sentence says opened-but-not-yet-booked",
        "已开盘" in _due and "待成交" in _due, _due)
    chk("pending fill: without a calendar the old honest admission stands",
        "尚无可成交日期" in pending_fill_line(_fla))
    chk("pending fill: a calendar that cannot reach the decision day prints nothing extra",
        fill_day_note(_fla, ["2026-11-01"], "2026-11-12") is None)

    # 7. the promise vs the receipt (r1572). r1571 published what will fill; nothing checked
    #    it once the bar arrived, and nothing noticed a decision left stranded when the panel
    #    moved past it. Both defects are fixtures here, not narrated.
    def _led_f(in_force, cash, filled=False, turn=0.0, nav=1.01604, bar="2026-11-11"):
        return {"seed": {"bar": "2026-10-23", "capital_cny": 1_000_000.0},
                "bars": [{"bar": bar, "nav": nav, "cash": cash, "filled": filled,
                          "turn": turn}],
                "book_in_force": in_force}

    _pf_live = dict(_pf3)
    _led_live = _led_f({"bar": "2026-11-11"}, 0.2992)
    _led_live["pending_fill"] = _pf_live
    _au = pending_fill_audit(_led_live)
    chk("pending audit: live record (decision on the head bar, no fill date yet) is clean",
        _au["ok"] and _au["code"] == "ok",
        "; ".join(_au["problems"]) or _au["code"])
    # the exact r1571 confusion: the record claims a held exposure the row does not print
    _led_bad = _led_f({"bar": "2026-11-11"}, 0.090616)
    _led_bad["pending_fill"] = dict(_pf_live)
    _au2 = pending_fill_audit(_led_bad)
    chk("pending audit: held_cash that is not the decision bar's own cash is a defect",
        _au2["ok"] is False and any("held_cash" in p for p in _au2["problems"]),
        "; ".join(_au2["problems"]))
    # a decision the panel has walked past with no fill date = the book silently never entered
    _led_stranded = _led_f({"bar": "2026-11-11"}, 0.2992, bar="2026-11-12")
    _led_stranded["bars"].insert(0, {"bar": "2026-11-11", "nav": 1.01604, "cash": 0.2992,
                                     "filled": False, "turn": 0.0})
    _led_stranded["pending_fill"] = dict(_pf)
    _au3 = pending_fill_audit(_led_stranded)
    chk("pending audit: a decision the panel moved past with no fill date is stranded",
        _au3["ok"] is False and any("no fill date" in p for p in _au3["problems"]),
        "; ".join(_au3["problems"]))
    # the fill landed: the row must be filled, turn the promised amount, and be in the log
    _led_done = _led_f({"bar": "2026-12-09"}, 0.0906, filled=True, turn=1.2598,
                       nav=1.02, bar="2026-11-12")
    _led_done["bars"].insert(0, {"bar": "2026-11-11", "nav": 1.01604, "cash": 0.2992,
                                 "filled": False, "turn": 0.0})
    _led_done["pending_fill"] = dict(_pf_live, fills_at_bar="2026-11-12")
    _added = sync_fill_log(_led_done)
    _au4 = pending_fill_audit(_led_done)
    chk("pending audit: a fired pending record reconciles with the row that filled it",
        _au4["ok"] and len(_added) == 1 and _added[0]["bar"] == "2026-11-12",
        "; ".join(_au4["problems"]) or "log=%s" % [e["bar"] for e in _led_done["fill_log"]])
    chk("fill log: appended once per filled row and never rewritten",
        sync_fill_log(_led_done) == [] and len(_led_done["fill_log"]) == 1)
    # ... and the receipt is money, not an index
    _fl = _led_done["fill_log"][0]
    chk("fill log: the receipt prices the fill on the row's own nav",
        abs(_fl["cost_cny"] - 1.2598 * CONFIG["cost_per_side"] * 1.02 * 1_000_000.0) < 2.0
        and abs(_fl["cost_bp_of_nav"] - 12.6) < 0.01,
        "cny=%s bp=%s" % (_fl["cost_cny"], _fl["cost_bp_of_nav"]))
    # a fill date that arrived without a filled row is the failure mode the record hides
    _led_nofill = _led_f({"bar": "2026-11-11"}, 0.2992, bar="2026-11-12")
    _led_nofill["bars"].insert(0, {"bar": "2026-11-11", "nav": 1.01604, "cash": 0.2992,
                                   "filled": False, "turn": 0.0})
    _led_nofill["pending_fill"] = dict(_pf_live, fills_at_bar="2026-11-12")
    sync_fill_log(_led_nofill)
    _au5 = pending_fill_audit(_led_nofill)
    chk("pending audit: a dated fill whose row never filled is a defect, not a pending record",
        _au5["ok"] is False and any("has arrived but its row is not filled" in p
                                    for p in _au5["problems"]),
        "; ".join(_au5["problems"]))
    chk("pending audit: no pending book is a clean code, not an absent verdict",
        pending_fill_audit(_led_f(None, 0.1))["code"] == "no_pending")

    # 7b. the roster (r1585). The engine drops `pending` on the fill bar and `books` keeps
    #     only the book now in force, so the names of the first real fill (2026-11-12, 12
    #     names, turnover 1.2598) existed nowhere after the fact. These legs drive the real
    #     engine over the real grid: the roster is not narrated, it is captured and audited.
    _fbars = sorted(f0.fill_rosters)
    chk("fill roster: the engine records the names of every fill it charges for",
        len(_fbars) == sum(1 for _, m in marks0 if m["filled"]) and len(_fbars) > 10,
        "rosters=%d fills=%d" % (len(_fbars), sum(1 for _, m in marks0 if m["filled"])))
    _bar0 = _fbars[-1]
    _ro0 = f0.fill_rosters[_bar0]
    chk("fill roster: entered/exited/kept is a partition of the two books",
        not (set(_ro0["entered"]) & set(_ro0["exited"]))
        and not (set(_ro0["kept"]) & (set(_ro0["entered"]) | set(_ro0["exited"])))
        and _ro0["n_before"] == len(_ro0["exited"]) + len(_ro0["kept"])
        and _ro0["n_after"] == len(_ro0["entered"]) + len(_ro0["kept"]),
        json.dumps({k: _ro0[k] for k in ("n_before", "n_after", "turnover")}))
    _row0 = {"bar": _bar0, "nav": 1.0, "filled": True, "turn": _ro0["turnover"],
             "n_held": _ro0["n_after"]}
    _led_ro = {"seed": {"bar": "x", "capital_cny": 1_000_000.0}, "bars": [dict(_row0)]}
    sync_fill_log(_led_ro, {_bar0: _ro0})
    chk("fill roster: a new receipt carries it and says where it came from",
        (_led_ro["fill_log"][0].get("roster") or {}).get("source")
        == "engine state at the fill")
    chk("fill audit: a receipt whose roster reconstructs its bar is clean",
        fill_log_audit(_led_ro)["ok"], "; ".join(fill_log_audit(_led_ro)["problems"]))
    # the same receipt as r1572 published it: cost, no names. That is a published defect,
    # and the replay is allowed to fill it in -- labelled, and only if the trade is the same.
    _led_old = {"seed": {"bar": "x", "capital_cny": 1_000_000.0}, "bars": [dict(_row0)]}
    sync_fill_log(_led_old)
    _bare = fill_log_audit(_led_old)
    chk("fill audit: a receipt that prices the trade but cannot name it is a defect",
        _bare["ok"] is False and any("no roster" in p for p in _bare["problems"]),
        "; ".join(_bare["problems"]))
    sync_fill_log(_led_old, {_bar0: _ro0})
    _back = _led_old["fill_log"][0]["roster"]
    chk("fill roster: a bare receipt gets the names from the same replay, and says so",
        _back.get("source") == "deterministic replay of the same panel" and _back.get("note"))
    chk("fill audit: after the backfill the same ledger is clean",
        fill_log_audit(_led_old)["ok"], "; ".join(fill_log_audit(_led_old)["problems"]))
    _wrong = dict(_ro0, turnover=float(_ro0["turnover"]) * 2.0)
    _led_w = {"seed": {"bar": "x", "capital_cny": 1_000_000.0}, "bars": [dict(_row0)]}
    sync_fill_log(_led_w, {_bar0: _wrong})
    chk("fill roster: another trade's roster is refused, never attached",
        "roster" not in _led_w["fill_log"][0]
        and fill_log_audit(_led_w)["ok"] is False)
    _led_mis = json.loads(json.dumps(_led_old))
    _led_mis["fill_log"][0]["roster"]["n_after"] = int(_ro0["n_after"]) + 1
    _mis = fill_log_audit(_led_mis)
    chk("fill audit: a roster holding a different book than the bar is a defect",
        _mis["ok"] is False and any("the bar holds" in p for p in _mis["problems"]),
        "; ".join(_mis["problems"]))

    # 8. the sibling-face disclosure (r1585). The leg has to disturb the thing it claims
    #    to separate: two files for one code, one tail ahead of the other.
    import tempfile
    _tmpd = tempfile.mkdtemp(prefix="fwd-sib-")
    assert os.path.isdir(_tmpd)
    hdr = "date,open,high,low,close,volume\n"
    for nm, tail, n in (("510300.csv", "2026-11-12", 2),
                        ("510050.csv", "2026-11-12", 2),
                        ("sh510300.csv", "2026-11-11", 2)):
        with open(os.path.join(_tmpd, nm), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(hdr)
            for i in range(n):
                d = tail if i == n - 1 else "2026-11-10"
                fh.write("%s,1,1,1,1,1\n" % d)
    with open(os.path.join(_tmpd, "sz000001.csv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(hdr)                      # header only: must not be read as a tail
    _old_dir = PATHS.daily_dir
    try:
        PATHS.daily_dir = _tmpd
        _s = sibling_faces("2026-11-11")
        chk("sibling faces: the bare tail is read from disk, not from the priced face",
            _s["bare_face_tail"] == "2026-11-12" and _s["bare_face_symbols"] == 2)
        chk("sibling faces: a header-only file is not a bar",
            _s["wide_face_symbols"] == 1)
        _s2 = sibling_faces("2026-11-12")
        chk("sibling faces: same tail -> no lag and no note (not a standing alarm)",
            _s2["priced_face_lags_bare_sessions"] is None and "note" not in _s2)
        # the lag must be a counted number when the calendar can reach it, and an honest
        # None when it cannot -- never a guess
        try:
            import exchange_calendar_audit as _CA
            _reach = "2026-11-12" in _CA.load_calendar()
        except Exception:                                # noqa: BLE001
            _reach = False
        chk("sibling faces: the lag is counted in official sessions (1 here), not in calendar days",
            (_s["priced_face_lags_bare_sessions"] == 1) if _reach
            else (_s["priced_face_lags_bare_sessions"] is None),
            "calendar_reaches_1112=%s lag=%s"
            % (_reach, _s["priced_face_lags_bare_sessions"]))
    finally:
        PATHS.daily_dir = _old_dir
    _s3 = sibling_faces(None)
    chk("sibling faces: on the live tree the lag is present exactly when the priced tail is behind",
        (_s3["priced_face_lags_bare_sessions"] is not None)
        == bool(_s3["bare_face_tail"] and _s3["priced_tail"]
                and _s3["bare_face_tail"] > _s3["priced_tail"]))

    print("SELFTEST " + ("OK" if ok else "FAILED"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--selftest" in args:
        sys.exit(selftest())
    cmd = args[0] if args else "run"
    opts = {}
    for a in args:
        if a.startswith("--") and "=" in a:
            k, v = a[2:].split("=", 1)
            opts[k] = v
    if cmd == "seed":
        sys.exit(seed(capital=float(opts.get("capital", 1_000_000))))
    if cmd == "calibrate":
        sys.exit(calibrate())
    if cmd == "carry":
        sys.exit(carry(fee_free=opts.get("fees") == "0"))
    if cmd == "rebase-audit":
        sys.exit(rebase_audit_face(write="--write" in args))
    if cmd == "pending-audit":
        _led = load_ledger()
        if _led is None:
            print("NO LEDGER -- nothing to audit", flush=True)
            sys.exit(2)
        _au = pending_fill_audit(_led)
        _pf = _led.get("pending_fill")
        print("pending_fill_check=%s code=%s head=%s pending=%s fills_at=%s log=%d"
              % ("OK" if _au["ok"] else "DEFECT", _au["code"],
                 _au["checked"].get("head_bar"), bool(_pf),
                 (_pf or {}).get("fills_at_bar"), len(_led.get("fill_log") or [])),
              flush=True)
        if _pf:
            print(pending_fill_line(_pf), flush=True)
        for _p in _au["problems"]:
            print("  PROBLEM " + _p, flush=True)
        sys.exit(0 if _au["ok"] else 1)
    sys.exit(run(rebase="--rebase" in args))