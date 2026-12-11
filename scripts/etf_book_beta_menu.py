"""ETF composite book -- today's ticket at every risk tier, on one page.

Why this exists: the book is sold at a *chosen* beta (target/beta_hat, de-risking only),
and the CEO page states one tier at a time. r1147 published the tier table (what each
beta returned), but "what do I actually buy at 0.30 instead of 0.20" still required
re-running the order script with `--beta` and reading two different files.

This script answers it in one command: same panel, same decision bar, same 20-bar grid --
only the de-risking multiplier changes -- so the four tickets are comparable line by line.

Reads (never recomputes) the published forward numbers in
results/etf_book_return_regime.json for expected return / drawdown per tier, and says
`None` when that face is missing instead of inventing a number.

Outputs:
  results/etf_book_beta_menu/MENU-<asof>.json   per-tier tickets + published stats
  docs/live_book/TICKET-MENU-<asof>.md          one page, one table per tier
  results/etf_book_beta_menu/latest.json        pointer to the newest menu

Exploratory: not a verdict, not investment advice, no ledger booking.
"""
import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import etf_composite_pf as F            # noqa: E402
from scripts import etf_phase_beta_target as BT     # noqa: E402
from scripts import etf_book_order as O             # noqa: E402
from scripts import etf_equity_alpha as AE          # noqa: E402
from scripts import etf_variants_null_rolling as V  # noqa: E402
from scripts.etf_asset_class import classify        # noqa: E402
from scripts.etf_book_ceo_page import panel_fingerprint, stress_stats  # noqa: E402
from scripts.etf_book_ceo_page import takeover_authority              # noqa: E402
from scripts.live_book_day_words import DATE_IN_TEXT       # noqa: E402  (one date pattern, r1375)
from config import PATHS                            # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(PATHS.results_dir, "etf_book_beta_menu")
DOC_DIR = os.path.join(BASE, "docs", "live_book")
REGIME_JSON = os.path.join(PATHS.results_dir, "etf_book_return_regime.json")
HITRATE_JSON = os.path.join(PATHS.results_dir, "etf_book_beta_estimator_hitrate.json")
# r2539: a ticket's beta is the risk we ASKED for (k is clipped at 1.0 and the book itself
# has drifted toward bonds), so the number a reader acts on and the number the book has
# historically landed on are two different facts. The ticket prints both.
DELIVERY_HORIZON = 250   # one year on this panel's session count
STRESS_DIR = os.path.join(OUT_DIR, "stress")
STRESS_WINDOWS = (1, 5, 20)

# Single writer, same lane as the CEO page it must agree with: docs/live_book/ is bm-a's
# face, so two hosts regenerating the menu would only produce a git race (R31 lineage).
# r2536: the *same* take-over gate as the page, not a second one. Until this line the two
# faces disagreed about who may write them, and the consequence was printed on disk: the CEO
# page advanced to 2026-12-04 while the ticket sat on decision day 2026-11-11, eighteen days
# of "the page says one thing in prose and the ticket under it cannot be acted on". A single
# writer that is not running is a stopped product (r1387), and the reader of a ticket acts on
# it -- so the gate is imported rather than re-implemented, and a take-over is named on the
# page (the writer line) so it cannot be mistaken for the owner writing.
MACHINE = os.path.join(BASE, "fleet", "machine.json")
HOST = "bm-a"
# r2760: the reader who adds money every month asks a second question the ticket never
# answered -- "which day do I send it". The answer belongs to guardrail one
# (research/BEHAVIOR_GUARDRAILS.md) and was measured on this same book; the page quotes it.
DCA_DAY_JSON = os.path.join(PATHS.results_dir, "etf_book_dca_day_offset.json")


def machine_id():
    try:
        with open(MACHINE, encoding="utf-8-sig") as fh:
            return json.load(fh).get("machine_id")
    except Exception:
        return None


def writer_allowed(mid):
    return mid == HOST or takeover_authority(mid) is not None

# the tiers named by r1147; kept in one place so page and tickets cannot disagree
BETAS = (0.10, 0.20, 0.30, 0.50)
NAV = 1_000_000.0


# ------------------------------------------------------------------ published stats
def published_tiers(path=REGIME_JSON):
    """beta -> {cagr_pct, sharpe, maxdd_pct} from the return-regime face, or {} if absent.

    Only the `observed` regime row is used: today's rate and zero-rate are alternate
    cash-rate assumptions, not alternate tiers.
    """
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for cell in d.get("cells") or []:
        if cell.get("regime") != "observed":
            continue
        b = cell.get("beta")
        if b is None:
            continue
        out[round(float(b), 4)] = {"cagr_pct": cell.get("cagr_pct"),
                                   "sharpe": cell.get("sharpe"),
                                   "maxdd_pct": cell.get("maxdd_pct"),
                                   "cash_share": cell.get("cash_share"),
                                   "bars": cell.get("bars"),
                                   "last_bar": cell.get("last_bar")}
    return out


# ------------------------------------------------------------------- CEO page agreement
CEO_DIR = os.path.join(BASE, "docs", "live_book")
# r2536 (measured, not assumed): this pair of faces was compared on the wrong quantity for
# as long as it has existed. The comment here used to say "the page's k_now IS the multiplier
# the rule produced" -- it is not. The executable ticket distinguishes them
# (results/etf_book_order/latest.json, 2026-12-04): k_rule 0.45663 is what the sizing rule
# alone says, k_now 0.431646 is what was ORDERED after the floor ladder capped it
# (k_rule_capped_by_floor == k_now). So a tier table, which is the rule's own arithmetic, is
# only comparable to k_rule; matching it against k_now mixes a floor cap into the tolerance
# and reports 3.6pp where the two rule implementations differ by 1.1pp. Both numbers are
# printed either way -- the field used is named, never silently swapped.
K_MATCH_TOL = 5e-3


def page_k_rule(page):
    """The page's rule multiplier, wherever it publishes it; None = it never did.

    Not `k_now`: on 2026-12-04 the executable ticket carries k_rule 0.45663 (what the sizing
    rule alone says) and k_now 0.431646 (what was ordered once the floor ladder capped it,
    `k_rule_capped_by_floor == k_now`). Only the first is the same object as a tier table.
    """
    if not isinstance(page, dict):
        return None
    gap = page.get("k_gap") if isinstance(page.get("k_gap"), dict) else {}
    return page.get("k_rule", gap.get("k_rule"))

def repair_panel_basis(close, openp):
    """Price the menu on the SAME panel basis the executable ticket sizes on.

    r2542: the two faces were compared for four rounds on a 1.10pp k gap and each round
    guessed at a different book ("two books with one name", "different inception", "different
    permission policy"). The gap is neither: `etf_book_order` repairs single-day quote flips
    before it measures (`REPAIR_PANEL` -> `AE.repair_flips`, 169 prints on the 2026-12-04
    panel) and this file did not. Repairing here reproduces the ticket's k_rule to the sixth
    decimal (0.456630 vs 0.45663) and the raw panel reproduces the menu's own 0.467638 to the
    same precision -- one basis, two readings, a 2.4% relative beta difference.

    A flip is a one-day level jump with no price behind it, so leaving it in inflates the
    book's measured beta and shrinks k: the tier table was selling slightly less risk than
    it named. This is the r2386 rule ("one ruler per comparison") applied to the panel.
    """
    fixed_c, fixed_o, n = AE.repair_flips(close, openp)
    return fixed_c, fixed_o, {"basis": "repair_flips",
                              "flip_prints_repaired": int(n),
                              "why": "the executable ticket sizes on this basis; two faces on "
                                     "two bases is a difference with no price behind it"}


def delivery_face(page_asof=None, path=HITRATE_JSON, horizon=DELIVERY_HORIZON):
    """What each tier actually landed on, read off the hitrate face -- never recomputed.

    The ticket is the one paper a reader acts on, and until r2539 it printed only the beta we
    asked for. That is a ceiling, not a promise: k is clipped at 1.0, and the book's own beta
    drifted from 0.44 to ~0.27 as it took on bonds. r2537 measured the gap (~2/3 delivered at
    beta 0.20 over a year) and r2538 showed no estimator and no permission policy closes it,
    so the honest thing on the page is the measured landing beside the ask.

    `delivered = target + mean_err` is the face's own arithmetic, not a second estimate: the
    face defines achieved = k * realised_beta and reports mean_err = mean(achieved - target).

    Absent face or absent horizon -> None (the page then says it has no number, never zero).
    """
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    row = next((h for h in (d.get("hits") or [])
                if int(h.get("horizon") or 0) == int(horizon)), None)
    if row is None:
        return None
    tiers = {}
    for t in row.get("tiers") or []:
        e = (t.get("by_estimator") or {}).get("expanding") or {}
        if t.get("tier") is None or e.get("mean_err") is None:
            continue
        b = round(float(t["tier"]), 4)
        tiers[b] = {"mean_err": float(e["mean_err"]),
                    "delivered": float(t["tier"]) + float(e["mean_err"]),
                    "hit_2pp": e.get("hit_2pp"), "n": e.get("n")}
    if not tiers:
        return None
    bar = d.get("panel_last_bar") or d.get("evidence_cutoff")
    # r2439: a section carries ONE date. This face is measured on the panel's last bar; when
    # the ticket is written from another bar, the page says so instead of letting the reader
    # assume the two numbers were struck on the same day.
    return {"source": os.path.relpath(path, BASE).replace(os.sep, "/"),
            "cutoff": d.get("evidence_cutoff"), "panel_last_bar": bar,
            "horizon": int(row.get("horizon") or horizon),
            "step": row.get("step"), "n_points": row.get("n_points"),
            "effective_independent": row.get("effective_independent"),
            "min_independent": d.get("min_independent"),
            "estimator": "expanding", "verdict": d.get("verdict"),
            # r2543: the basis travels with the numbers. The four k rows on this page are
            # struck on the repaired panel (repair_panel_basis) and until r2543 this column
            # was not, so "what the tier landed on" and "what k says" were two rulers -- the
            # exact error r2386 names. Now the page can print which one each number used.
            "panel_basis": d.get("panel_basis"),
            "on_page_bar": (page_asof is not None
                            and str(bar or "") == str(page_asof)),
            "tiers": tiers}


def contribution_face(path=DCA_DAY_JSON):
    """Which day of the month the monthly contribution lands on -- measured, not asserted.

    r2760. Guardrail one pins the contribution to a calendar day; r2758 measured whether
    that day earns anything (five within-month offsets, same book, same starts) and the
    answer was no. The reading is owned by the guardrail face, so this page quotes it
    verbatim: a re-burn changes the sentence, and a reading struck on another book is
    printed as a mismatch rather than passed off as this ticket's answer (r2543 family).

    Absent face -> None; the page then says it has no number, never "the day does not matter".
    """
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    book = ((d.get("criteria") or {}).get("book")) or ""
    if not book.startswith("bond-free, n_hold=5, rebal=20, vol_target=0.08"):
        return {"mismatch": True, "book": book or "?",
                "source": os.path.relpath(path, BASE).replace(os.sep, "/")}
    crit = d.get("criteria") or {}
    cash = d.get("cash_path") or {}
    return {"source": os.path.relpath(path, BASE).replace(os.sep, "/"),
            "cutoff": d.get("evidence_cutoff"),
            "n_starts": d.get("n_starts"),
            "offsets": {str(k): float(v)
                        for k, v in (d.get("median_irr_pct_by_offset") or {}).items()},
            "spread_pp": d.get("median_irr_spread_pp"),
            "spread_line_pp": crit.get("H1_median_irr_spread_pp_max"),
            "gap_pp": crit.get("gap_pp"),
            "max_gap_pp": d.get("max_gap_pp"),
            "share_starts_gap_gt_2pp": d.get("share_starts_gap_gt_2pp"),
            "cash_median_scale": cash.get("median_scale"),
            "cash_median_weight": cash.get("median_cash_weight"),
            "verdict": d.get("verdict")}


def ceo_page_face(asof, doc_dir=CEO_DIR):
    """Machine twin of the CEO one-pager for that date, or None when it is not on disk.

    The page and this menu are two producers of one book (the r1290 two-face class): the
    page mirrors the published executable ticket, the menu recomputes four tickets. Its
    JSON -- not its prose -- is what makes the comparison exact. Absent file -> None.
    """
    p = os.path.join(doc_dir, "LIVE-BOOK-%s.json" % str(asof).replace("-", ""))
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    d["_path"] = os.path.relpath(p, BASE)
    return d


def reconcile_page(menu, page, dec_bar=None, tol_cny=1.0, ticket_at=None):
    """Pick the tier the page actually published and diff it against that tier's ticket.

    Selection is by k, not by name: if no tier reproduces the page's k, the two faces are
    not selling the same book and that is the finding. Diffs are reported, never smoothed.

    r2542: two things make the amount columns incomparable even when the book is identical,
    and both are printed on the page itself -- it prices the roster on `priced_bar` (not on
    the bar the roster was decided) and it sizes at `k_now` (the floor-capped order) rather
    than at the rule's k. So `ticket_at(k, beta, price_bar)` rebuilds the same tier on the
    page's own two coordinates before any lot is compared; without that callback the old
    behaviour (compare the rule's own ticket) is kept and `size_field` says which one ran.
    """
    if page is None:
        return None
    # r2536: compare rule to rule. `_k_rule` is the page's "what the sizing rule alone says";
    # `k_now` is the size it ended up ordering (floor-capped). A tier table can only be
    # checked against the first. Falling back to k_now keeps the old behaviour on pages that
    # never published k_rule, and the field actually used travels on the result.
    k_page = page_k_rule(page)
    k_field = "k_rule"
    if k_page is None:
        k_page = page.get("k_now")
        k_field = "k_now"
    out = {"page": page.get("_path"), "page_k": k_page, "k_field": k_field,
           "k_now": page.get("k_now"), "checked": [], "diffs": [], "ok": False}
    cand = [r for r in menu if r.get("k") is not None]
    if k_page is None or not cand:
        out["diffs"].append("%s missing on one side (page %r / tiers %d)"
                            % (k_field, k_page, len(cand)))
        return out
    best = min(cand, key=lambda r: abs(float(r["k"]) - float(k_page)))
    out["matched_beta"] = float(best["beta"])
    out["matched_k"] = float(best["k"])
    if abs(out["matched_k"] - float(k_page)) > K_MATCH_TOL:
        out["diffs"].append("k not reproduced (%s): page %.5f vs nearest tier %.5f (beta %.2f)"
                            % (k_field, float(k_page), out["matched_k"], out["matched_beta"]))
        return out
    tk = best.get("ticket") or {}
    out["size_field"] = "rule_at_decided_bar"
    k_exec = page.get("k_now")
    pbar = page.get("priced_bar") or page.get("evidence_cutoff")
    if ticket_at is not None and k_exec is not None:
        built = ticket_at(float(k_exec), float(best["beta"]), pbar)
        if built:
            tk = built
            out["size_field"] = "page_k_now@%s" % pbar
    if not tk:
        out["diffs"].append("menu tier beta %.2f has no ticket" % out["matched_beta"])
        return out
    mine = {n["symbol"]: n for n in tk.get("order") or []}
    theirs = {n.get("symbol"): n for n in page.get("order") or []}
    if set(mine) != set(theirs):
        out["diffs"].append("name set differs: menu-only %s / page-only %s"
                            % (sorted(set(mine) - set(theirs)),
                               sorted(set(theirs) - set(mine))))
    out["checked"].append("names=%d" % len(mine))
    for sym in sorted(set(mine) & set(theirs)):
        a, b = mine[sym].get("lots"), theirs[sym].get("lots")
        if a != b:
            out["diffs"].append("lots %s: menu %s vs page %s" % (sym, a, b))
    out["checked"].append("lots")
    for label, a, b in (("book_amount", tk.get("book_amount"), page.get("book_amount_cny")),
                        ("cash_amount", tk.get("cash_amount"), page.get("cash_amount_cny"))):
        if a is None or b is None:
            out["diffs"].append("%s missing (menu %r / page %r)" % (label, a, b))
        elif abs(float(a) - float(b)) > tol_cny:
            out["diffs"].append("%s: menu %.2f vs page %.2f" % (label, float(a), float(b)))
    out["checked"].append("book+cash")
    bar_page, bar_menu = page.get("book_decided_at"), dec_bar
    if bar_page and bar_menu and str(bar_page)[:10] != str(bar_menu)[:10]:
        out["diffs"].append("decision bar differs: menu %s vs page %s"
                            % (str(bar_menu)[:10], str(bar_page)[:10]))
    out["checked"].append("decided_bar")
    out["ok"] = not out["diffs"]
    return out


# ------------------------------------------------------------------------ ticket menu
def _ticket_at(score, close, dec_bar, nav, classes, n_hold=O.N_HOLD):
    """Rebuild one tier on the page's own coordinates: roster on the decision bar, prices on
    the bar the page priced (`priced_bar`), size at the page's own k. Returns a callable or
    None when there is nothing to rebuild on -- never a silently different ticket."""
    if dec_bar is None:
        return None

    def build(k, beta, price_bar):
        try:
            pbar = pd.Timestamp(price_bar) if price_bar else dec_bar
        except (TypeError, ValueError):
            pbar = dec_bar
        if pbar not in close.index:
            pbar = dec_bar
        return O.build_ticket(score.loc[dec_bar], close.loc[pbar], k, nav,
                              n_hold=n_hold, classes=classes)
    return build


def ticket_menu(score, close, dec_bar, k_by_beta, nav=NAV, classes=None, n_hold=O.N_HOLD):
    """One whole-lot ticket per tier, all ranked on the SAME decision bar."""
    rows = []
    for beta in sorted(k_by_beta):
        k = k_by_beta[beta]
        tk = None if (dec_bar is None or k is None) else O.build_ticket(
            score.loc[dec_bar], close.loc[dec_bar], k, nav, n_hold=n_hold, classes=classes)
        rows.append({"beta": float(beta), "k": None if k is None else round(float(k), 6),
                     "ticket": tk})
    return rows


# ------------------------------------------------------------------------- risk in money
def stress_inputs_digest(close, priced_bar, capital, windows, menu):
    """What the cached stress numbers were computed FROM, not when they were computed.

    The cache file name is the priced bar, and the bar is what a repaired print or a
    ticket rescale leaves untouched: a flip fix in the middle of the panel rewrites the
    worst window without moving today's date, and the menu's k can move without the panel
    moving at all. Keying the replay on the date alone therefore hands back numbers for a
    world that no longer exists -- the cache form of the r1372/r1373 staleness family.
    """
    h = hashlib.sha256()
    h.update(("bar|%s|cap|%.4f|win|%s" % (
        priced_bar, float(capital or 0.0), ",".join(str(int(w)) for w in windows))).encode())
    ks = ",".join("%.8f:%s" % (float(r.get("beta")), "none" if r.get("k") is None else "%.10f" % float(r["k"]))
                  for r in menu or [])
    h.update(("|k|" + ks).encode())
    # one implementation of the panel hash, shared with the CEO page's own replay cache
    h.update(("|panel|" + panel_fingerprint(close)).encode())
    return h.hexdigest()


def tier_stress(menu, close, capital, priced_bar, cache_dir=STRESS_DIR,
                windows=STRESS_WINDOWS):
    """Worst N-day window for EACH tier, in percent and in yuan, on one shared panel.

    The menu already prices what each tier buys and what it returned; it does not say
    what a bad month costs. Scaling k does not scale the answer: the windows are
    compounded, so a 0.5x book does not lose exactly half of a 1.0x book's worst 20 days.
    Every tier is therefore walked separately through the same arithmetic the CEO page
    uses (stress_stats), rather than multiplied afterwards.

    Cached per (priced bar, capital, panel content, ticket scale): re-walking the panel
    every tick is cost without information, but a cache keyed on the date alone replays
    numbers for a panel that has since been repaired (see stress_inputs_digest). A cache
    written before this digest existed is a MISS, not a hit. Absent panel -> None per
    tier, never a zero.
    """
    cache = os.path.join(cache_dir, "STRESS-%s-%d-%s.json" % (
        str(priced_bar).replace("-", ""), int(round(float(capital or 0.0))),
        "_".join(str(int(w)) for w in windows)))
    inputs_sha = None if close is None else stress_inputs_digest(
        close, priced_bar, capital, windows, menu)
    if os.path.exists(cache):
        try:
            with open(cache, encoding="utf-8") as fh:
                c = json.load(fh)
            if (c.get("priced_bar") == str(priced_bar) and inputs_sha is not None
                    and c.get("inputs_sha256") == inputs_sha):
                # JSON turns the beta keys into strings; the caller keys by number
                return {float(k): v for k, v in (c.get("tiers") or {}).items()}
        except (OSError, ValueError):
            pass
    out = {}
    try:
        if close is None:
            return {float(r["beta"]): None for r in menu}
        legs_all = {}
        for r in menu:
            tk = r.get("ticket") or {}
            legs = {}
            for n in tk.get("order") or []:
                sym = n.get("symbol")
                w = float(n.get("weight") or 0.0)
                if sym in close.columns:
                    legs[sym] = close[sym].astype(float).pct_change().fillna(0.0) * w
                else:
                    legs[sym] = pd.Series(0.0, index=close.index)
            legs_all[float(r["beta"])] = legs
        for beta, legs in legs_all.items():
            book = pd.DataFrame(legs).sum(axis=1) if legs else None
            out[beta] = stress_stats(book, windows=windows, capital=capital)
    except Exception:
        return {float(r["beta"]): None for r in menu}
    try:
        os.makedirs(cache_dir, exist_ok=True)
        with open(cache, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"priced_bar": str(priced_bar), "capital_cny": capital,
                       "inputs_sha256": inputs_sha, "tiers": out}, fh,
                      ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
    except OSError:
        pass
    return out


def caveats_list():
    """The honesty block, in one place: a probe re-rendering an old menu must not retype it."""
    return [
        "票池=现存 ETF，存在幸存者偏差",
        "票面按收盘价折算，未计冲击成本与涨跌停",
        "k 每 %d 个交易日重算，段内实际β仍会漂移" % O.REBAL,
        "回测列读自 results/etf_book_return_regime.json（observed 档），非本页现算",
        "最坏窗口=决策日权重摆回整段面板的复利最坏 N 日，现金 0 息，非策略实际路径",
        # r1749: this line used to say "a real cash desk should ladder" as if that were free.
        # The lock-gap face priced it, so the menu quotes the price instead of the advice --
        # one implementation (etf_book_order.cash_ladder_caveat), never a second copy here.
        O.cash_ladder_caveat()["line"].lstrip("- ").strip(),
    ]


def render(menu, asof, dec_bar, nav, caveats, recon=None, staleness=None, writer=None,
           delivery=None, contribution=None):
    # r1684: the page used to open with "今天的票" while every price on it was struck on the
    # decision bar -- the 11-06 page said 今天 over a 10-14 book, sixteen sessions stale and
    # four sessions past the rebalance that should have replaced it. A ticket is the one paper
    # a reader acts on, so the day it was priced belongs in the title, and the distance to the
    # page (and to the next rebalance) is printed rather than left to arithmetic (r1664 family).
    dec = str(dec_bar)[:10] if dec_bar else None
    st = staleness or {}
    L = ["# 决策日 %s 的票：四个风险档各买什么（页面 %s）" % (dec or "?", asof), ""]
    L += ["同一套引擎、同一批票、同一个决策日 **%s**、同样 %d 个交易日换仓与 8bp 成本；"
          % (dec_bar, O.REBAL), "唯一变动的是降险系数 k = 目标β / 实际β（只降不升杠杆）。",
          "名义本金 ¥%s。" % f"{nav:,.0f}", ""]
    if writer:
        L += ["> 本页由 **%s** 代笔：owner **%s** 已静默 **%.1f 小时**（门 %.0f 小时），"
              "按同一把接管尺写，不是 owner 自己写的。"
              % (writer.get("writer"), writer.get("owner"),
                 float(writer.get("owner_silent_h") or 0.0), float(writer.get("gate_h") or 0.0)), ""]
    if st.get("td_gap"):
        L += ["> 价与权重都按 **%s** 的收盘算；这一页写于 **%s**，中间过了 %d 个交易日。"
              % (dec or "?", asof, st["td_gap"]), ""]
    if st.get("superseded_at"):
        L += ["> **这张票已经被换掉了**：**%s** 那根 bar 就是下一个调仓日，页面比它晚——"
              "照这张单下单之前先看最新一版。" % st["superseded_at"], ""]
    elif st.get("td_to_next_rebalance"):
        L += ["> 这份票还能用 **%d 个交易日**（按本面板的交易日计，第 %d 根 bar 换仓；"
              "日历日期要过节假日表，这里不猜）。"
              % (st["td_to_next_rebalance"], st.get("rebal_every") or O.REBAL), ""]
    L += ["| 目标β | 实际 k | 买股票 | 留现金 | 回测年化 | 回测回撤 | 夏普 |",
          "|---|---|---|---|---|---|---|"]
    for r in menu:
        p = r.get("published") or {}
        tk = r.get("ticket") or {}
        L.append("| %.2f | %s | %s | %s | %s | %s | %s |" % (
            r["beta"],
            "-" if r["k"] is None else "%.3f" % r["k"],
            "-" if not tk else "¥%s" % f"{tk['book_amount']:,.0f}",
            "-" if not tk else "¥%s" % f"{tk['cash_amount']:,.0f}",
            "-" if p.get("cagr_pct") is None else "%.2f%%" % p["cagr_pct"],
            "-" if p.get("maxdd_pct") is None else "%.2f%%" % p["maxdd_pct"],
            "-" if p.get("sharpe") is None else "%.2f" % p["sharpe"]))
    if any(r.get("published") is None for r in menu):
        L += ["", "> 注：缺 `results/etf_book_return_regime.json` 的面，回测列留空——不是 0。"]
    if any(r.get("stress") for r in menu):
        L += ["", "## 每档最坏的连续 N 个交易日（现金 0 息，本金全额口径）", "",
              "> 把该档 **%s** 的权重原封不动摆回整段面板，取最坏的连续 N 日——不是策略实际路径，" % (dec or "?"),
              "> 是「同一批票、同样的钱」能遇到的最坏窗口。k 只降不升，所以档位越低亏得越少，",
              "> 但不是按比例缩小（窗口是复利口径）。", "",
              "| 目标β | 最坏 1 日 | 最坏 5 日 | 最坏 20 日 |",
              "|---|---|---|---|"]
        for r in menu:
            st = r.get("stress") or {}
            cell = []
            for n in STRESS_WINDOWS:
                w = (st.get("worst") or {}).get("%dd" % n)
                if not w:
                    cell.append("-")
                elif w.get("cny") is None:
                    cell.append("%.2f%%" % w["pct"])
                else:
                    cell.append("%.2f%%（¥%s）" % (w["pct"], f"{w['cny']:,.0f}"))
            L.append("| %.2f | %s | %s | %s |" % (r["beta"], cell[0], cell[1], cell[2]))
        span = next((r["stress"] for r in menu if r.get("stress")), {})
        if span.get("first"):
            L += ["", "口径窗：%s → %s，共 %d 个交易日。"
                  % (span["first"], span["last"], span["n_days"])]
    else:
        L += ["", "> 注：无面板，最坏窗口列不给数——不是「从没亏过」。"]
    if delivery == "absent":
        L += ["", "## 这一档历史上真正到手多少 β（票面是上限，不是承诺）", "",
              "> 注：β 交付面（`results/etf_book_beta_estimator_hitrate.json`）不在盘上，"
              "这一列不给数——不是「票面达标」。"]
    elif isinstance(delivery, dict):
        L += ["", "## 这一档历史上真正到手多少 β（票面是上限，不是承诺）", "",
              "> 票上的 β 是**要**的风险，不是承诺：k 只降不升，书自己一年比一年像债。",
              "> 下表在**同一批网格点、同一年前瞻窗**上把每档各买一次，量事后真正持有的 β——",
              "> 读自 `%s`（cutoff **%s**，规则自己的估计器），不是本页现算。"
              % (delivery["source"], delivery.get("cutoff") or "?"), ""]
        basis = delivery.get("panel_basis") or {}
        if basis.get("basis"):
            L += ["> 面板基：**%s**（修平 %s 处单日报价翻转）——与本页四档 k 用的是同一张面板，"
                  "所以「交付多少 β」和「k 说多少」是同一把尺子（r2386/r2543）。"
                  % (basis["basis"], basis.get("flip_prints_repaired", "?")), ""]
        else:
            L += ["> 注意：那张面没记录它量在哪张面板上，本页无法证明它和四档 k 同尺——"
                  "数按面照印，口径存疑（r2543）。", ""]
        if not delivery.get("on_page_bar"):
            L += ["> 注意：那张面量在面板 **%s** 上，本页的价按 **%s** 算——两组数不是同一天量的。"
                  % (delivery.get("panel_last_bar") or "?", dec or "?"), ""]
        L += ["| 目标β | 一年窗实际交付 | 与目标之差 | ±2pp 命中率 |", "|---|---|---|---|"]
        for r in menu:
            dl = (delivery.get("tiers") or {}).get(round(float(r["beta"]), 4))
            if not dl:
                L.append("| %.2f | - | - | - |" % r["beta"])
            else:
                L.append("| %.2f | %.3f | %+.3f | %s |" % (
                    r["beta"], dl["delivered"], dl["mean_err"],
                    "-" if dl.get("hit_2pp") is None else "%.0f%%" % (dl["hit_2pp"] * 100.0)))
        eff, need = delivery.get("effective_independent"), delivery.get("min_independent")
        if eff is not None and need is not None and float(eff) < float(need):
            L += ["", "> 这张表只有 **%.2f** 个独立前瞻窗（门槛 %.0f）——点估计这么来的，"
                  "撑不起「谁更准」的定论；但它足以否掉「票面 β 就是会到手」（r2520/r2537）。"
                  % (float(eff), float(need))]
    # r2760: the monthly-contribution question, answered from the face that measured it.
    L += ["", "## 每月加钱投哪一天（定投日）", ""]
    if contribution == "absent":
        L += ["> 注：定投日面（`%s`）不在盘上，这一节不给数——不是「哪一天都一样」。"
              % os.path.relpath(DCA_DAY_JSON, BASE).replace(os.sep, "/"), ""]
    elif isinstance(contribution, dict) and contribution.get("mismatch"):
        L += ["> 注意：盘上那张定投日面量在**另一本书**上（`%s`），与本页的票不是同一本，"
              "这一节因此不给数（r2543：两把尺子不能拼成一句话）。"
              % (contribution.get("book") or "?"), ""]
    elif isinstance(contribution, dict):
        offs = contribution.get("offsets") or {}
        L += ["> 同一本书、同一批起点，只把每月注资日从月初挪开——读自 `%s`"
              "（cutoff %s），不是本页现算。"
              % (contribution.get("source") or "?", contribution.get("cutoff") or "?"), "",
              "| 注资日 | 中位年化 IRR |", "|---|---|"]
        for key in sorted(offs, key=lambda x: int(x)):
            L.append("| 月内第 %s 个交易日 | %.2f%% |" % (key, offs[key]))
        L += ["", "5 个偏移中位差 **%.2fpp**（判线 %.1fpp），逐起点最大差 **%.2fpp**、"
              "**%d** 个起点里没有一个越过 %spp —— 注资日不是收益变量，固定日只为纪律。"
              % (contribution.get("spread_pp") or 0.0,
                 contribution.get("spread_line_pp") or 1.0,
                 contribution.get("max_gap_pp") or 0.0,
                 contribution.get("n_starts") or 0,
                 ("%g" % contribution["gap_pp"]) if contribution.get("gap_pp") else "2")]
        if contribution.get("cash_median_scale") is not None:
            L += ["", "> 注资当天平均只有 **%.1f%%** 落进书里（现金腿权重 %.1f%%）："
                  "定投先买书，留多少现金由书自己决定。"
                  % (contribution["cash_median_scale"] * 100.0,
                     (contribution.get("cash_median_weight") or 0.0) * 100.0)]
    for r in menu:
        tk = r.get("ticket")
        L += ["", "## β=%.2f（k=%.3f）" % (r["beta"], r["k"] or 0.0), ""]
        if not tk:
            L += ["- 无票（决策日缺失或该档无历史估计）"]
            continue
        L += ["| 代码 | 权重 | 参考价 | 手数 | 金额 |", "|---|---|---|---|---|"]
        for n in tk["order"]:
            L.append("| %s | %.2f%% | %s | %s | %s |" % (
                n["symbol"], n["weight"] * 100.0,
                "-" if n["price"] is None else "%.4f" % n["price"],
                "-" if n["lots"] is None else str(n["lots"]),
                "-" if n["amount"] is None else "¥%s" % f"{n['amount']:,.0f}"))
        L += ["", "现金腿 %s：¥%s（不足一手零头 ¥%s 未再分配）" % (
            tk["cash_leg"], f"{tk['cash_amount']:,.0f}",
            f"{tk['cash_amount'] - nav * tk['cash_weight']:,.2f}")]
    L += ["", "## 与 CEO 一页纸对账（同一天、同一本书）", ""]
    if recon is None:
        L += ["> 注：同一页面日（%s）的 CEO 一页纸（`docs/live_book/LIVE-BOOK-%s.json`）不在盘上，"
              "对账跳过——不是「已对账」。" % (asof, str(asof).replace("-", "")), ""]
    elif recon.get("ok"):
        L += ["- ✅ 一致：β=%.2f（k=%.3f）这一档逐行复现一页纸的票——%s；股票金额与现金金额"
              "同一分钱内相等。**这两页是同一本书，不是两个模型。**"
              % (recon["matched_beta"], recon["matched_k"],
                 "、".join(recon.get("checked") or [])), ""]
    else:
        L += ["- ❌ **不一致**——菜单与一页纸不是同一本书，先看下表再照单执行：", ""]
        L += ["  - " + d for d in (recon.get("diffs") or ["（无差异明细，机制故障）"])]
        L += [""]
    L += ["## 诚实口径", ""]
    L += ["- " + c for c in caveats]
    L += ["- 档位选择是 CEO 的决定；本页只把四档摆在一起，不推荐哪一档。", ""]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------- run
def run(nav=NAV, betas=BETAS):
    mid = machine_id()
    if not writer_allowed(mid):
        print("etf_book_beta_menu: machine=%s is not the writer (%s) -> honest no-op, "
              "nothing written" % (mid, HOST))
        return 0
    # None means "the owner is writing"; a block means this host is holding the pen for a
    # silent owner, and the page says so (a take-over that reads like the owner is worse
    # than the staleness it prevents -- r1387).
    take = takeover_authority(mid)
    close, openp, amt, feats = F.build_panel()
    close, openp, basis = repair_panel_basis(close, openp)
    classes = pd.Series(classify(list(close.columns)))
    cols = [c for c in close.columns if classes[c] in V.KEEP]
    score = F.build_score(close[cols], amt[cols], feats)
    mkt_col = next((c for c in BT.MKT if c in close.columns), None)
    if mkt_col is None:
        print("FATAL: no 510300 column on the panel")
        return 2
    ser, _turnover, _gap = F.run_next_open(close[cols], openp[cols], amt[cols], feats,
                                           O.REBAL, n_hold=O.N_HOLD, cost=F.COST, score=score)
    idx = ser.index.intersection(close[mkt_col].index)
    rp, rm = BT.rets(ser.reindex(idx)), BT.rets(close[mkt_col].reindex(idx))

    grid = [d for d in close.index if d >= pd.Timestamp("2020-01-01")]
    gpos = (len(grid) - 1) // O.REBAL * O.REBAL if grid else 0
    dec_bar = grid[gpos] if grid else None
    asof = str(ser.index[-1].date())
    # The reader's question about a ticket is "how old is it, and for how long is it good".
    # Both halves come from this one grid: sessions since the decision bar, and sessions left
    # until the bar that replaces it. The next rebalance is normally one grid step away and
    # therefore not yet on the panel, so it is counted in bars rather than dated -- a calendar
    # date would need the holiday table, and guessing one is how a page starts lying.
    staleness = {"page_day": asof,
                 "decided_at": None if dec_bar is None else str(dec_bar.date()),
                 "rebal_every": int(O.REBAL)}
    if dec_bar is not None:
        gap = int(sum(1 for d in close.index if dec_bar < d <= ser.index[-1]))
        staleness["td_gap"] = gap
        nxt = grid[gpos + O.REBAL] if gpos + O.REBAL < len(grid) else None
        staleness["td_to_next_rebalance"] = (int(sum(1 for d in close.index
                                                    if nxt <= d <= ser.index[-1]))
                                             if nxt is not None else max(O.REBAL - gap, 0))
        if nxt is not None:
            staleness["superseded_at"] = str(nxt.date())

    k_by_beta = {}
    for b in betas:
        sched = O.k_schedule(rp, rm, b)
        k_ser = O.in_force(sched, idx).dropna()
        k_by_beta[b] = None if not len(k_ser) else float(k_ser.iloc[-1])
    cls_map = dict(zip(close.columns, classes))
    menu = ticket_menu(score, close, dec_bar, k_by_beta, nav=nav, classes=cls_map)
    pub = published_tiers()
    for r in menu:
        r["published"] = pub.get(round(r["beta"], 4))
    stress = tier_stress(menu, close, nav, asof) if dec_bar is not None else {}
    for r in menu:
        r["stress"] = stress.get(round(float(r["beta"]), 4))
    # the CEO page is produced upstream in the same chain leg-order, so today's twin exists
    # whenever both producers ran; a mismatch here is the reader seeing two books.
    recon = reconcile_page(menu, ceo_page_face(asof), dec_bar=dec_bar,
                           ticket_at=_ticket_at(score, close, dec_bar, nav, cls_map))
    dlv = delivery_face(asof)
    contrib = contribution_face()

    caveats = caveats_list()
    caveats.append("面板口径=翻转修复后（修 %d 处单日报价翻转，与可执行票同一块面板）："
                   "未修时同一规则在这块面板上读出的 k 高约 1.10pp，那是读数差不是两本书"
                   "（r2542）" % basis["flip_prints_repaired"])
    payload = {"evidence_cutoff": asof,
               "book_decided_at": None if dec_bar is None else str(dec_bar.date()),
               "nav": float(nav), "rebal": O.REBAL, "n_hold": O.N_HOLD,
               "cost_bp_per_side": O.COST_BP, "betas": list(map(float, betas)),
               "menu": menu, "published_source": os.path.relpath(REGIME_JSON, BASE),
               "published_found": bool(pub),                "ceo_page_recon": recon,
               "delivery_face": dlv,
               "contribution_day_face": contrib,
               "panel_basis": basis,
               "ticket_age": staleness,
               "writer": take or {"writer": mid, "owner": HOST, "took_over": False},
               "caveats": caveats}

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(DOC_DIR, exist_ok=True)
    js = os.path.join(OUT_DIR, "MENU-%s.json" % asof)
    with open(js, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    md = os.path.join(DOC_DIR, "TICKET-MENU-%s.md" % asof)
    with open(md, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(menu, asof, None if dec_bar is None else str(dec_bar.date()), nav,
                       caveats, recon=recon, staleness=staleness, writer=take,
                       delivery=dlv if dlv else "absent",
                       contribution=contrib if contrib else "absent"))
    with open(os.path.join(OUT_DIR, "latest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"evidence_cutoff": asof, "menu": os.path.relpath(js, BASE),
                   "page": os.path.relpath(md, BASE)}, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print("menu: %s | decided %s | age %s td | %s td to the next rebalance%s"
          % (asof, dec_bar, staleness.get("td_gap"),
             staleness.get("td_to_next_rebalance"),
             (" (SUPERSEDED at %s)" % staleness.get("superseded_at"))
             if staleness.get("superseded_at") else ""))
    print("writer: %s%s" % (mid, "" if not take else
                            " (take-over: owner %s silent %.1f h > %.0f h)"
                            % (HOST, take["owner_silent_h"], take["gate_h"])))
    for r in menu:
        tk = r["ticket"] or {}
        p = r["published"] or {}
        print("  beta %.2f k=%.3f book=%s cash=%s | published cagr=%s dd=%s"
              % (r["beta"], r["k"] or 0.0,
                 "-" if not tk else "%.0f" % tk["book_amount"],
                 "-" if not tk else "%.0f" % tk["cash_amount"],
                 p.get("cagr_pct"), p.get("maxdd_pct")))
    if recon is None:
        print("  agree with CEO page: n/a (no LIVE-BOOK-%s.json on disk)"
              % asof.replace("-", ""))
    elif recon.get("ok"):
        print("  agree with CEO page: YES (beta %.2f reproduces the published ticket, %s)"
              % (recon["matched_beta"], ", ".join(recon.get("checked") or [])))
    else:
        print("  agree with CEO page: NO -- %s" % "; ".join(recon.get("diffs") or ["?"]))
    if dlv:
        print("beta delivery (H=%d, %s): %s" % (
            dlv["horizon"], dlv["source"],
            ", ".join("b%.2f->%.3f" % (b, v["delivered"])
                      for b, v in sorted(dlv["tiers"].items()))))
    else:
        print("beta delivery: face absent -> the page says it has no number, not zero")
    print("wrote %s" % os.path.relpath(md, BASE))
    return 0


# -------------------------------------------------------------------------------- check
def check(pointer=None, panel_bar=None):
    """Cheap freshness gate: does the newest ticket sit on the bar the panel now prices?

    r2539: this leg used to be a bare `run` in the chain table, so a round on a host that may
    not write (the owner kept the pen) returned rc0 having written nothing and the leg read
    green while the ticket aged -- r2536 measured that shape at eighteen days. A check that can
    say STALE (rc2, the word the chain's refresh arm pays on) is what turns it into a self-heal
    (r1850 family, r2475).

    Only a host that may write says STALE. When the owner is alive and silent < the gate, `run`
    is an honest no-op by design, and a STALE the refresh cannot fix is exactly the loop r1850
    names. No face on disk, or a face that never recorded its bar -> STALE (nothing to read).
    """
    mid = machine_id()
    if not writer_allowed(mid):
        print("etf_book_beta_menu check: machine=%s may not write (owner %s keeps the pen) "
              "-> CHECK OK (not this host's to rebuild)" % (mid, HOST))
        return 0
    ptr = pointer or os.path.join(OUT_DIR, "latest.json")
    try:
        with open(ptr, encoding="utf-8") as fh:
            p = json.load(fh)
        with open(os.path.join(BASE, p.get("menu") or ""), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError, TypeError):
        print("etf_book_beta_menu check: no readable menu face on disk -> CHECK STALE "
              "(rebuild it)")
        return 2
    stored = doc.get("evidence_cutoff") if isinstance(doc, dict) else None
    if not stored:
        print("etf_book_beta_menu check: the face never recorded the bar it priced -> "
              "CHECK STALE (rebuild it)")
        return 2
    from scripts import etf_book_forward as FW      # 0.05s, reads the panel tails only
    cur = panel_bar or FW.panel_last_bar()
    if not cur:
        print("etf_book_beta_menu check: CHECK OK (panel bar not verifiable)")
        return 0
    if str(stored) != str(cur):
        print("etf_book_beta_menu check: CHECK STALE -- the ticket priced %s, the live panel "
              "is %s (rebuild it)" % (stored, cur))
        return 2
    print("etf_book_beta_menu check: CHECK OK (ticket on %s)" % stored)
    return 0


# -------------------------------------------------------------------------- selftest
def selftest():
    fails = []
    ran = [0]

    def chk(name, cond):
        # r2543: the denominator used to be a hand-written constant, so three new legs
        # still printed "52/52" and the count could only ever drift away from the truth
        # (r1935 family). Count what actually ran.
        ran[0] += 1
        if not cond:
            fails.append(name)

    ts = pd.Timestamp("2026-10-29")
    # panel fixtures are date-indexed frames row-selected by the decision bar, exactly as
    # the live path does -- a symbol-indexed Series would pass here and crash live.
    px = pd.DataFrame([{"AAA": 10.0, "BBB": 20.0, "CCC": 40.0}], index=[ts])
    sc = pd.DataFrame([{"AAA": 3.0, "BBB": 2.0, "CCC": 1.0}], index=[ts])
    k = {0.10: 0.10, 0.20: 0.20, 0.30: 0.30, 0.50: 1.00}
    menu = ticket_menu(sc, px, ts, k, nav=100_000.0, n_hold=3)

    chk("one row per tier", len(menu) == 4)
    chk("tiers sorted", [r["beta"] for r in menu] == [0.10, 0.20, 0.30, 0.50])
    chk("whole lots", all((n["shares"] or 0) % 100 == 0
                          for r in menu for n in (r["ticket"] or {}).get("order", [])))
    chk("book+cash == nav",
        all(abs((r["ticket"]["book_amount"] + r["ticket"]["cash_amount"]) - 100_000.0) < 0.011
            for r in menu))
    books = [r["ticket"]["book_amount"] for r in menu]
    chk("book monotone in beta", all(b2 >= b1 for b1, b2 in zip(books, books[1:])))
    chk("k=1 cash is lot dust", 0 <= menu[-1]["ticket"]["cash_amount"] < 100 * 40.0)
    names = [[n["symbol"] for n in r["ticket"]["order"]] for r in menu]
    chk("same names across tiers", all(n == names[0] for n in names))

    tmp = os.path.join(OUT_DIR, "_selftest_missing_regime.json")
    chk("absent regime -> {} not zeros", published_tiers(tmp) == {})

    none_menu = ticket_menu(sc, px, None, k, nav=100_000.0, n_hold=3)
    chk("no decision bar -> tickets None",
        len(none_menu) == 4 and all(r["ticket"] is None for r in none_menu))
    unk = ticket_menu(sc, px, ts, {0.20: None}, nav=100_000.0, n_hold=3)
    chk("unknown k -> None ticket", unk[0]["ticket"] is None and unk[0]["k"] is None)

    px2 = pd.Series({"AAA": 10.0, "BBB": float("nan"), "CCC": 40.0})
    sc2 = pd.Series({"AAA": 3.0, "BBB": 2.0, "CCC": 1.0})
    t2 = O.build_ticket(sc2, px2, 0.6, 100_000.0, n_hold=3, lot=100)
    chk("missing price -> None amount",
        any(n["amount"] is None for n in t2["order"])
        and t2["book_amount"] < 100_000.0 * 0.6 + 1e-6)

    md = render(menu, "2026-10-29", "2026-10-29", 100_000.0, ["caveat-A"])
    chk("page has all tiers", all(("β=%.2f" % b) in md for b in k))
    chk("page carries caveats", "caveat-A" in md)

    tmp2 = os.path.join(OUT_DIR, "_selftest_regime.json")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(tmp2, "w", encoding="utf-8") as f:
        json.dump({"cells": [
            {"beta": 0.2, "regime": "observed", "cagr_pct": 9.1, "sharpe": 0.9,
             "maxdd_pct": -12.5},
            {"beta": 0.2, "regime": "zero", "cagr_pct": 99.9, "sharpe": 9.9,
             "maxdd_pct": -0.1}]}, f)
    got2 = published_tiers(tmp2)
    chk("only observed row", got2.get(0.2, {}).get("cagr_pct") == 9.1)
    try:
        os.remove(tmp2)
    except OSError:
        pass

    # 14-18. the worst-window block: deeper at higher k, non-proportional, yuan, absent
    days = pd.date_range("2026-10-01", periods=8, freq="D")
    closes = pd.DataFrame({"AAA": [10.0, 11.0, 9.0, 9.5, 8.0, 8.5, 9.0, 9.2],
                           "BBB": [20.0, 22.0, 18.0, 19.0, 17.0, 18.0, 18.5, 19.0]},
                          index=days)
    scf = pd.DataFrame({"AAA": 3.0, "BBB": 2.0}, index=[days[0]])
    m2 = ticket_menu(scf, closes, days[0], {0.20: 0.20, 1.00: 1.00},
                     nav=100_000.0, n_hold=2)
    sdir = os.path.join(OUT_DIR, "_selftest_stress")
    st2 = tier_stress(m2, closes, 100_000.0, "2026-10-01", cache_dir=sdir, windows=(1, 3))
    lo, hi = st2.get(0.2) or {}, st2.get(1.0) or {}
    chk("L14 stress: both tiers get a worst 1-day", bool((lo.get("worst") or {}).get("1d"))
        and bool((hi.get("worst") or {}).get("1d")))
    if (lo.get("worst") or {}).get("1d") and (hi.get("worst") or {}).get("1d"):
        chk("L15 stress: the fuller book has the deeper 1-day",
            hi["worst"]["1d"]["pct"] < lo["worst"]["1d"]["pct"])
        w = [ (r["ticket"] or {}).get("book_amount", 0.0) / 100_000.0 for r in m2 ]
        ratio = (w[1] / w[0]) if w[0] else None
        naive = lo["worst"]["3d"]["pct"] * ratio if ratio else None
        chk("L16 stress: compounding is not the linear rescale of a smaller tier",
            naive is not None and hi["worst"]["3d"]["pct"] > naive + 1e-9)
        one = hi["worst"]["1d"]
        chk("L17 stress: yuan == pct x capital (to the printed rounding)",
            one.get("cny") is not None and one["cny"] < 0
            and abs(one["cny"] - one["pct"] / 100.0 * 100_000.0) <= 5.0)
    else:
        chk("L16 stress: compounding is not the linear rescale of a smaller tier", False)
        chk("L17 stress: yuan == pct x capital", False)
    none2 = tier_stress(m2, None, 100_000.0, "2026-10-01", cache_dir=sdir)
    chk("L18 stress: absent panel -> None per tier, never 0",
        set(none2) == {0.2, 1.0} and all(v is None for v in none2.values()))
    chk("L19 stress: the cached face replays the same numbers",
        (tier_stress(m2, closes, 100_000.0, "2026-10-01", cache_dir=sdir,
                     windows=(1, 3)).get(1.0) or {}).get("worst")
        == (hi.get("worst")))
    # L19b r1374: a repaired panel on the SAME bar is a cache MISS, not a replay. Without
    # the content digest the file name (the bar) says "same world" and the reader gets the
    # previous world's worst window.
    import json as _json
    cache_file = os.path.join(sdir, "STRESS-20261001-100000-1_3.json")
    recorded = _json.load(open(cache_file, encoding="utf-8")).get("inputs_sha256") if os.path.exists(cache_file) else None
    chk("L19b stress: the cache file records what it was computed from", bool(recorded))
    repaired = closes.copy()
    repaired.iloc[-2:, :] = repaired.iloc[-2:, :].values * 0.75      # a repair that moves the worst 1-day
    fresh = tier_stress(m2, repaired, 100_000.0, "2026-10-01", cache_dir=sdir, windows=(1, 3))
    chk("L19b stress: a same-bar panel repair is recomputed, never replayed",
        (fresh.get(1.0) or {}).get("worst") != (hi.get("worst")))
    try:
        import shutil
        shutil.rmtree(sdir, ignore_errors=True)
    except OSError:
        pass

    # 20-21. the page tells the reader the risk, and says so when it cannot
    m3 = ticket_menu(scf, closes, days[0], {0.20: 0.20, 1.00: 1.00},
                     nav=100_000.0, n_hold=2)
    st3 = tier_stress(m3, closes, 100_000.0, "2026-10-01",
                      cache_dir=os.path.join(OUT_DIR, "_selftest_stress2"), windows=(1, 3))
    for r in m3:
        r["stress"] = st3.get(round(float(r["beta"]), 4))
    md3 = render(m3, "2026-10-01", "2026-10-01", 100_000.0, ["caveat-A"])
    chk("L20 page carries the worst-window table with money",
        "最坏的连续" in md3 and "¥-" in md3)
    for r in m3:
        r["stress"] = None
    md4 = render(m3, "2026-10-01", "2026-10-01", 100_000.0, ["caveat-A"])
    chk("L21 page says no panel instead of pretending it never lost",
        "无面板" in md4 and "最坏的连续" not in md4)
    try:
        import shutil as _sh
        _sh.rmtree(os.path.join(OUT_DIR, "_selftest_stress2"), ignore_errors=True)
    except OSError:
        pass

    # 22-27. the CEO-page agreement: a reader must never see two different books
    base_menu = ticket_menu(sc, px, ts, {0.20: 0.20, 1.00: 1.00}, nav=100_000.0, n_hold=3)
    tier = next(r for r in base_menu if r["beta"] == 0.20)["ticket"]

    def _page(k_now=0.20, lots_shift=None, extra=None, book=None, cash=None, bar="2026-10-29"):
        rows = []
        for n in tier["order"]:
            lots = n["lots"] if lots_shift is None else n["lots"] + lots_shift
            rows.append({"symbol": n["symbol"], "lots": lots,
                         "amount_cny": n["amount"]})
        if extra:
            rows.append({"symbol": extra, "lots": 1, "amount_cny": 1.0})
        return {"k_now": k_now,
                "book_amount_cny": tier["book_amount"] if book is None else book,
                "cash_amount_cny": tier["cash_amount"] if cash is None else cash,
                "order": rows, "book_decided_at": bar, "_path": "fixture"}

    r_ok = reconcile_page(base_menu, _page(), dec_bar="2026-10-29")
    chk("L22 recon: same book -> ok", bool(r_ok) and r_ok["ok"]
        and r_ok["matched_beta"] == 0.20 and not r_ok["diffs"])
    r_lots = reconcile_page(base_menu, _page(lots_shift=1), dec_bar="2026-10-29")
    chk("L23 recon: a one-lot drift on any name is caught",
        not r_lots["ok"] and any("lots" in d for d in r_lots["diffs"]))
    r_name = reconcile_page(base_menu, _page(extra="ZZZ"), dec_bar="2026-10-29")
    chk("L24 recon: an extra name on the page is caught",
        not r_name["ok"] and any("name set" in d for d in r_name["diffs"]))
    chk("L25 recon: no page -> None, never a silent pass",
        reconcile_page(base_menu, None, dec_bar="2026-10-29") is None)
    r_k = reconcile_page(base_menu, _page(k_now=0.35), dec_bar="2026-10-29")
    chk("L26 recon: a k no tier reproduces is a finding, not a nearest match",
        not r_k["ok"] and any("k not reproduced" in d for d in r_k["diffs"]))
    r_cash = reconcile_page(base_menu, _page(cash=tier["cash_amount"] + 5.0),
                            dec_bar="2026-10-29")
    chk("L27 recon: a five-yuan cash drift is caught",
        not r_cash["ok"] and any("cash_amount" in d for d in r_cash["diffs"]))

    # L28-L32 (r1684). A ticket is the paper a reader acts on, so the page may not say "today"
    # about a book struck on another bar. Every today-word that survives must sit on a line
    # carrying its own date; the 11-06 issue opened with one over a 10-14 book.
    def _bare_today_words(text):
        return [ln for ln in text.splitlines()
                if any(w in ln for w in ("今天", "今日", "今晚"))
                and not DATE_IN_TEXT.search(ln)]

    dated_md = render(menu, "2026-10-29", "2026-10-29", 100_000.0, ["caveat-A"])
    chk("L28 ticket page carries no undated today-word", not _bare_today_words(dated_md))
    chk("L29 ticket title names the decision bar",
        dated_md.splitlines()[0].startswith("# 决策日 2026-10-29"))
    stale_md = render(menu, "2026-11-06", "2026-10-14", 100_000.0, ["caveat-A"],
                      staleness={"td_gap": 17, "rebal_every": 20,
                                 "td_to_next_rebalance": 3})
    chk("L30 a ticket says how long it is good for",
        "还能用 **3 个交易日**" in stale_md and "17 个交易日" in stale_md)
    chk("L31 a superseded ticket says so, with the bar that replaced it",
        "已经被换掉了" in render(menu, "2026-11-06", "2026-10-14", 100_000.0, ["caveat-A"],
                                 staleness={"td_gap": 25, "rebal_every": 20,
                                            "superseded_at": "2026-11-11"})
        and not _bare_today_words(stale_md))
    fresh_md = render(menu, "2026-10-29", "2026-10-29", 100_000.0, ["caveat-A"],
                      staleness={"td_gap": 0, "rebal_every": 20,
                                 "td_to_next_rebalance": 20})
    chk("L32 a fresh ticket does not claim it was replaced",
        "已经被换掉了" not in fresh_md and "价与权重都按" not in fresh_md)

    # L33-L37 (r2536). The ticket is the page a reader acts on, and it was frozen on decision
    # day 2026-11-11 for eighteen days because this guard asked `mid == HOST` while the CEO
    # page beside it already granted a take-over after six silent hours. Fixing one face and
    # not its twin is how the same fact rots in a second place (r2432), so the gate is
    # imported, and the four branches are pinned here rather than assumed.
    chk("L33 the owner may always write its own lane", writer_allowed(HOST))
    dead = takeover_authority("bm-c", silence_h=432.0) or {}
    chk("L34 a silent owner hands the pen over, and says who took it",
        dead.get("took_over") is True and dead.get("owner") == HOST
        and dead.get("writer") == "bm-c" and dead.get("owner_silent_h") == 432.0)
    chk("L35 a live owner keeps the pen (3.0 h < the 6 h gate)",
        takeover_authority("bm-c", silence_h=3.0) is None)
    chk("L36 an unreadable identity may not write, and silence cannot be read as a blank host",
        not writer_allowed(None) and not writer_allowed(""))
    took_md = render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["caveat-A"], writer=dead)
    chk("L37 the page names the take-over and only then",
        "代笔" in took_md and "bm-c" in took_md
        and "代笔" not in render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["caveat-A"]))

    # L38-L39 (r2536). The two faces were compared on k_now -- the size the ticket ORDERED
    # after the floor ladder capped it -- against tiers that are the rule's own arithmetic.
    # On 2026-12-04 that printed a 3.6pp gap when the rule implementations differ by 1.1pp.
    r_rule = reconcile_page(base_menu, dict(_page(k_now=0.10), k_rule=0.20),
                            dec_bar="2026-10-29")
    chk("L38 recon compares rule to rule, not the floor-capped size it ordered",
        r_rule["k_field"] == "k_rule" and r_rule["matched_beta"] == 0.20 and r_rule["ok"])
    r_fb = reconcile_page(base_menu, _page(k_now=0.20), dec_bar="2026-10-29")
    chk("L39 a page that never published k_rule still compares on k_now",
        r_fb["k_field"] == "k_now" and r_fb["ok"])

    # L40-L45 (r2539). The page printed only the beta we ASKED for. r2537 measured what the
    # book actually landed on and r2538 proved no estimator or permission policy closes the
    # gap, so the ask and the landing belong on the same paper -- with the landing's own date,
    # its own power reading, and "no number" (never zero) when the face is missing.
    fid = os.path.join(OUT_DIR, "_selftest_hitrate.json")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(fid, "w", encoding="utf-8") as f:
        json.dump({"evidence_cutoff": "2026-12-04", "panel_last_bar": "2026-12-04",
                   "min_independent": 10.0, "verdict": "FX",
                   "hits": [{"horizon": 250, "step": 20, "n_points": 3,
                             "effective_independent": 2.4,
                             "tiers": [{"tier": 0.2, "by_estimator": {"expanding": {
                                 "mean_err": -0.0643, "hit_2pp": 0.1176, "n": 3}}}]}]},
                  f)
    dl = delivery_face("2026-12-04", path=fid, horizon=250)
    chk("L40 delivery: reads the measured landing, not the target",
        dl is not None and abs(dl["tiers"][0.2]["delivered"] - 0.1357) < 5e-4
        and abs(dl["tiers"][0.2]["mean_err"] + 0.0643) < 5e-4)
    chk("L41 delivery: an absent face is None, never a zero gap",
        delivery_face("2026-12-04", path=fid + ".nope", horizon=250) is None)
    md_d = render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["caveat-A"], delivery=dl)
    chk("L42 page prints the delivered beta and its ±2pp rate",
        "| 0.20 | 0.136 | -0.064 | 12% |" in md_d)
    md_abs = render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["caveat-A"],
                    delivery="absent")
    chk("L43 no face -> the page says it has no number, and prints no tier row",
        "不给数" in md_abs and "| 0.20 | 0.1" not in md_abs)
    chk("L44 the low power reading is named on the page",
        "2.40" in md_d and "门槛 10" in md_d)
    dl2 = delivery_face("2026-12-05", path=fid, horizon=250)
    chk("L45 a face measured on another bar is disclosed as another day",
        dl2 is not None and dl2["on_page_bar"] is False
        and "不是同一天量的" in render(menu, "2026-12-05", "2026-12-05", 100_000.0,
                                      ["caveat-A"], delivery=dl2))
    # L45b-c (r2543). The delivered column and the four k rows must be struck on one panel.
    # A face that does not say which panel it measured on cannot prove that, so the page
    # prints the doubt instead of letting two rulers pass as one comparison (r2386).
    with open(fid, "w", encoding="utf-8") as f:
        json.dump({"evidence_cutoff": "2026-12-04", "panel_last_bar": "2026-12-04",
                   "min_independent": 10.0, "verdict": "FX",
                   "panel_basis": {"basis": "repair_flips", "flip_prints_repaired": 169},
                   "hits": [{"horizon": 250, "step": 20, "n_points": 3,
                             "effective_independent": 12.4,
                             "tiers": [{"tier": 0.2, "by_estimator": {"expanding": {
                                 "mean_err": -0.0721, "hit_2pp": 0.1176, "n": 3}}}]}]},
                  f)
    dlb = delivery_face("2026-12-04", path=fid, horizon=250)
    chk("L45b delivery carries the panel basis it was measured on",
        dlb is not None and (dlb.get("panel_basis") or {}).get("basis") == "repair_flips"
        and (dlb["panel_basis"] or {}).get("flip_prints_repaired") == 169)
    chk("L45c the page prints which panel the delivered beta was struck on",
        "repair_flips" in render(menu, "2026-12-04", "2026-12-04", 100_000.0,
                                 ["caveat-A"], delivery=dlb)
        and "169" in render(menu, "2026-12-04", "2026-12-04", 100_000.0,
                            ["caveat-A"], delivery=dlb))
    undeclared = dict(dlb)
    undeclared.pop("panel_basis", None)
    chk("L45d a face that never recorded its basis is disclosed as unprovable, not assumed",
        "口径存疑" in render(menu, "2026-12-04", "2026-12-04", 100_000.0,
                            ["caveat-A"], delivery=undeclared))
    try:
        os.remove(fid)
    except OSError:
        pass

    # L46-L48 (r2539). The chain carried this producer as a bare `run`, so a no-op round read
    # green for eighteen days (r2536). The check says STALE -- the word the refresh pays on --
    # on a moved panel and on a face that is not there, and stays quiet when the bar matches.
    import contextlib as _cl
    import io as _io
    body = os.path.join(OUT_DIR, "_selftest_menu.json")
    ptr = os.path.join(OUT_DIR, "_selftest_latest.json")
    with open(body, "w", encoding="utf-8") as f:
        json.dump({"evidence_cutoff": "2026-12-04"}, f)
    with open(ptr, "w", encoding="utf-8") as f:
        json.dump({"menu": os.path.relpath(body, BASE)}, f)

    def _quiet(fn, *a, **kw):
        buf = _io.StringIO()
        with _cl.redirect_stdout(buf):
            rc = fn(*a, **kw)
        return rc, buf.getvalue()

    rc_moved, out_moved = _quiet(check, ptr, "2026-12-05")
    rc_same, out_same = _quiet(check, ptr, "2026-12-04")
    rc_none, out_none = _quiet(check, ptr + ".nope", "2026-12-04")
    chk("L46 check: a moved panel is STALE (rc2) in the chain's own word",
        rc_moved == 2 and "STALE" in out_moved and "2026-12-05" in out_moved)
    chk("L47 check: the face on the live bar is OK", rc_same == 0 and "CHECK OK" in out_same)
    chk("L48 check: no face on disk is STALE, not green",
        rc_none == 2 and "STALE" in out_none)
    for p in (body, ptr):
        try:
            os.remove(p)
        except OSError:
            pass

    # L49-L50 (r2542). Four rounds of "the menu and the ticket disagree by 1.10pp" were read
    # as two different books. They price the same book on two different panel bases: the
    # ticket repairs single-day quote flips, the menu did not. These two legs pin the basis
    # (a one-day flip must not move anything) and the disclosure (the count travels on the
    # payload, so the page can name it rather than guess at it).
    flip_idx = pd.DatetimeIndex(["2021-01-04", "2021-01-05", "2021-01-06", "2021-01-07",
                                 "2021-01-08"])
    f_close = pd.DataFrame({"AAA": [10.0, 5.0, 10.0, 10.5, 11.0],
                            "BBB": [20.0, 20.4, 20.2, 20.6, 20.8]}, index=flip_idx)
    f_open = pd.DataFrame({"AAA": [10.1, 5.05, 10.1, 10.6, 11.1],
                           "BBB": [20.1, 20.5, 20.3, 20.7, 20.9]}, index=flip_idx)
    rc_close, rc_open, rbasis = repair_panel_basis(f_close, f_open)
    raw_max = float(f_close["AAA"].pct_change().abs().max())
    fixed_max = float(rc_close["AAA"].pct_change().abs().max())
    chk("L49 panel basis: a one-day flip print is flattened before anything is measured",
        raw_max > 0.4 and fixed_max < 0.35 and rbasis["flip_prints_repaired"] >= 1)
    chk("L50 panel basis: the repaired count travels on the face, never a silent fix",
        isinstance(rbasis.get("flip_prints_repaired"), int)
        and rbasis["basis"] == "repair_flips" and bool(rbasis.get("why")))

    # L51-L52 (r2542). The page prices the roster on a LATER bar and sizes at the floor-capped
    # k_now -- both facts printed on it. Grading the rule's own ticket against that order
    # reported seven lot differences on a book that is identical. The callback rebuilds the
    # same tier on the page's two coordinates; without it the old comparison still runs, and
    # `size_field` says which one did.
    ts2 = ts + pd.Timedelta(days=1)
    px_lt = pd.DataFrame([{"AAA": 10.0, "BBB": 20.0, "CCC": 40.0},
                          {"AAA": 11.0, "BBB": 22.0, "CCC": 44.0}], index=[ts, ts2])
    sc_lt = pd.DataFrame({"AAA": 3.0, "BBB": 2.0, "CCC": 1.0}, index=[ts])
    m_lt = ticket_menu(sc_lt, px_lt, ts, {0.20: 0.20}, nav=100_000.0, n_hold=3)
    _ta = _ticket_at(sc_lt, px_lt, ts, 100_000.0, None, n_hold=3)
    late = _ta(0.15, 0.20, str(ts2.date()))
    page_lt = {"k_rule": 0.20, "k_now": 0.15, "priced_bar": str(ts2.date()),
               "book_amount_cny": late["book_amount"], "cash_amount_cny": late["cash_amount"],
               "order": [{"symbol": n["symbol"], "lots": n["lots"]} for n in late["order"]],
               "book_decided_at": str(ts.date()), "_path": "fixture"}
    r_like = reconcile_page(m_lt, page_lt, dec_bar=str(ts.date()), ticket_at=_ta)
    chk("L51 recon: rebuilt on the page's own priced_bar and k_now -> same book",
        r_like["ok"] and r_like["size_field"].startswith("page_k_now@"))
    r_old = reconcile_page(m_lt, page_lt, dec_bar=str(ts.date()))
    chk("L52 recon: without that basis the lots differ and size_field names the comparison",
        not r_old["ok"] and r_old["size_field"] == "rule_at_decided_bar"
        and any("lots" in d for d in r_old["diffs"]))

    # L53-L55 (r2760). The ticket now answers "which day do I send the money". Three legs:
    # an absent face must say it has no number (not "the day does not matter"), a face struck
    # on another book must be refused rather than quoted, and a same-book face must reach the
    # page carrying its own digits (never a number typed into this script).
    cpath = os.path.join(OUT_DIR, "_selftest_dca_day.json")
    chk("L53 contribution face absent -> None, page says it has no number",
        contribution_face(cpath) is None
        and "不在盘上" in render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["c"],
                                 contribution="absent"))
    other_book = {"criteria": {"book": "bond-free, n_hold=12, rebal=20, vol_target=0.08",
                               "H1_median_irr_spread_pp_max": 1.0, "gap_pp": 2.0},
                  "median_irr_pct_by_offset": {"1": 1.0}, "median_irr_spread_pp": 0.0,
                  "n_starts": 3, "max_gap_pp": 0.0, "share_starts_gap_gt_2pp": 0.0,
                  "verdict": "X", "evidence_cutoff": "2026-12-04", "cash_path": {}}
    with open(cpath, "w", encoding="utf-8") as fh:
        json.dump(other_book, fh)
    chk("L54 a face on another book is refused, not quoted",
        (contribution_face(cpath) or {}).get("mismatch") is True
        and "另一本书" in render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["c"],
                                 contribution=contribution_face(cpath)))
    same_book = json.loads(json.dumps(other_book))
    same_book["criteria"]["book"] = "bond-free, n_hold=5, rebal=20, vol_target=0.08, 10bp/side"
    same_book["median_irr_pct_by_offset"] = {"1": 7.0, "5": 7.4}
    same_book["median_irr_spread_pp"] = 0.4
    same_book["max_gap_pp"] = 0.9
    same_book["n_starts"] = 12
    with open(cpath, "w", encoding="utf-8") as fh:
        json.dump(same_book, fh)
    page_c = render(menu, "2026-12-04", "2026-12-04", 100_000.0, ["c"],
                    contribution=contribution_face(cpath))
    chk("L55 same-book face reaches the page with its own digits",
        "7.40%" in page_c and "0.40pp" in page_c and "0.90pp" in page_c)
    try:
        os.remove(cpath)
    except OSError:
        pass

    total = ran[0]
    if fails:
        print("etf_book_beta_menu selftest FAIL %d/%d: %s" % (len(fails), total, ", ".join(fails)))
        return 1
    print("etf_book_beta_menu selftest %d/%d PASS" % (total, total))
    return 0


def main(argv):
    args = argv[1:]
    if "--selftest" in args:
        return selftest()
    if "check" in args:
        return check()
    nav = NAV
    for a in args:
        if a.startswith("--nav="):
            nav = float(a.split("=", 1)[1])
    return run(nav=nav, betas=BETAS)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))