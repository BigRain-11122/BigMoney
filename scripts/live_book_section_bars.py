"""One page, many bars -- which bar is each section of the CEO page actually priced on?

The operator page declares a single `priced_bar` at the top, and a reader naturally takes
every number below it as that day's. On 2026-11-11 the page on disk said 2026-11-10 while:

  * its `sibling`/`bets`/`concentration`/`sleeve_paths`/`exposure_timing`/`entry_gate`
    sections carried `evidence_cutoff = 2026-11-06`,
  * its capital table's last column read `止 2026-11-09` (a full bar behind),
  * its `cost_tape`/`vol_window`/`lookahead`/`sample_window` sections sat on 2026-10-30/26.

None of those is a bug in itself -- a section legitimately prices the bar its face was last
built on. What is missing is the word: the page never says so, so two sections quoting
different days look like two sections quoting one day that disagree (r1177 family: the two
figures are both true, but each one's universe is unstated).

This face answers that single question for every section it can find, and it is the ONE
implementation the smoke legs read when they have to decide whether a page-side difference is
a page defect or a different day (`_page_elsewhere_note`), so the answer cannot drift between
the face and the gates.

Two boundaries this face is careful about:

  * a section with no dated field is `unknown`, never assumed to share the headline -- the
    headline is exactly the claim under audit;
  * `lag_sessions` is counted on the official exchange calendar, not on our own panels
    (r1286: a panel cannot audit its own lateness).

Usage:
    python scripts/live_book_section_bars.py run
    python scripts/live_book_section_bars.py check
    python scripts/live_book_section_bars.py selftest
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import exchange_calendar_audit as CA  # noqa: E402  (the official calendar owner)

PAGE_DIR = os.path.join(ROOT, "docs", "live_book")
LATEST = os.path.join(PAGE_DIR, "latest.json")
OUT = os.path.join(ROOT, "results", "live_book_section_bars.json")
OUT_MD = os.path.join(ROOT, "results", "live_book_section_bars.md")

# the page writer spells the same idea three ways depending on the section's age
BAR_FIELDS = ("priced_bar", "evidence_cutoff", "panel_last_bar", "asof", "bar")
HEADLINE_FIELDS = ("priced_bar", "evidence_cutoff")

# r1617: BAR_FIELDS was written from the spellings the page *header* uses, and 11 of the 19
# sections the page then called "no date at all, unverifiable" were carrying one under a name
# this list never asked for -- `rate_date` on the cash yield, `spot_date` on the cash balance,
# `as_of` on the forward face, `panel_bar` on the live quote, `face_asof`, `session`. Telling
# a reader "this cannot be checked" about a section that states exactly which day it prices is
# the r1611 shape one floor up. Widening is FORM-checked, never name-trusted, because two
# neighbouring fields on this same page would be read wrong by a naive widening:
#   * `agreement.same_decision_bar` is the string "True" (a claim, not a day);
#   * `permission.decision_date` is "2026-12-09" -- the NEXT rebalance, i.e. the one date in
#     this file that must never be read as the bar a section is priced on.
BAR_FIELDS_LOOSE = ("as_of", "rate_date", "repo_rate_date", "spot_date", "panel_bar",
                    "quote_date", "face_asof", "session", "trade_date", "nav_date",
                    "data_date", "face_date")
_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}")

# r1655: the scan above only ever looked at a section's OWN top level, so two sections that
# do state which day they price were filed as "carries no date at all": `priced_faces` names
# the bar under each paper it compares (`faces.card` / `faces.ticket` / `faces.page`) and
# `research_arc` names it per case (`rows[].evidence_cutoff`) beside its `cutoffs` list.
# Reading one level deeper is the same FORM rule as r1617 -- the value must look like a day,
# never a name trusted for its spelling -- plus one guard the flat scan did not need: a
# section may carry MORE than one day (a study priced on two worlds), and adopting either
# one would be a guess. So a nested day is used only when every date leaf in the section
# agrees; a disagreement is published with its paths instead of hidden as "undated".
SCHEDULE_FIELDS = ("decision_date", "next_rebalance_date")
MAX_SCAN_DEPTH = 4

# r1656: "carries no date" held two opposite states and the reader got one word for both.
# A pointer block (paths the page links to) and a block of human ages (hours since a machine
# last wrote) are never going to carry a bar -- asking for one every round is a permanent,
# unpayable finding, and a bucket that can never empty stops being read. So the section that
# KNOWS it is not a measurement says so; anything else that has no date stays in the
# stamp-missing bucket where it can be acted on. The reason is an enum, not free text: a
# string nobody can validate would let any section exempt itself.
NO_BAR_REASONS = ("pointer_block", "human_ages", "not_a_measurement")
NO_BAR_REASON_TXT = {
    "pointer_block": "指针块（只列它引用的文件，本身不是一次测量）",
    "human_ages": "人事年龄（机器多久没写心跳，时间量不是价格日）",
    "not_a_measurement": "非测量块",
}


def _nested_dates(v, path="", depth=0):
    """(path, day) for every date-shaped leaf under a section, schedule fields skipped."""
    out = []
    if depth > MAX_SCAN_DEPTH:
        return out
    if isinstance(v, dict):
        for k, x in v.items():
            if str(k) in SCHEDULE_FIELDS:
                continue
            out.extend(_nested_dates(x, ("%s.%s" % (path, k)).lstrip("."), depth + 1))
    elif isinstance(v, (list, tuple)):
        for i, x in enumerate(v):
            out.extend(_nested_dates(x, "%s[%d]" % (path, i) if path else "[%d]" % i,
                                     depth + 1))
    elif isinstance(v, str) and _ISO_DAY.match(v.strip()):
        out.append((path, v.strip()[:10]))
    return out


def nested_conflicts(d):
    """The days a section disagrees with itself about, or None when it states one or none."""
    days = _nested_dates(d) if isinstance(d, dict) else []
    distinct = sorted({day for _, day in days})
    if len(distinct) < 2:
        return None
    return {"dates": distinct,
            "where": ["%s=%s" % (p, day) for p, day in days][:8]}


# A page behind by more than this many sessions is not "a different day", it is a page
# nobody refreshed -- that stays a hard finding on every host, not a note.
MAX_LAG_SESSIONS = 5

MIXED = "PAGE_MIXES_BARS"
SINGLE = "PAGE_ON_ONE_BAR"
# r1653: every DATED section on the headline bar, plus a bucket of sections carrying no date
# at all. MIXED claimed a lag the page's own counts denied (47 of 47 on one day), and the
# smoke leg that demands MIXED have something behind it went red on a correct page.
SINGLE_UNDATED = "PAGE_ON_ONE_BAR_WITH_UNDATED"
# r1316: nothing behind the headline, but a section read a NEWER bar (a lane finished
# today while the book's own panel still sits on yesterday). That is the opposite
# finding from a lag, so it cannot share the word MIXED with it.
AHEAD = "PAGE_AHEAD_OF_BAR"
NO_PAGE = "NO_PAGE"
NO_HEADLINE = "HEADLINE_UNKNOWN"

# A section sitting on an old bar has two very different causes, and printing them as one
# word leaves nobody able to act (r1199: a red that measures half the causes is not
# actionable): the section is a research face whose own check still passes (it stopped
# because that is the bar it was graded on), or nothing in the chain re-runs it at all.
# The only machine-readable half is the second one -- we can ask the shared leg list
# whether any leg names this section's artifact. That is a NAME match, stated as such;
# it does not claim the leg passed, only that a producer exists.
MIN_NAME_FOR_MATCH = 8

# r1623: `guarded_by == []` was printed as "nothing re-runs this section", and that is
# false for a section the page computes itself on every build -- which is exactly the four
# cash sections. They sit on the last bar of `data/repo_daily`, a lane that lives on
# another machine (update_repo.py / bm-a, this host only reads it), so a reader was told
# "nobody re-ran this" about numbers recomputed minutes ago whose only possible next move
# is upstream. The page now publishes where each self-computed section's number comes
# from; this face compares that panel's own last bar with the bar the section states, and
# calls it a writer debt only when the panel moved and the section did not.
CHAIN_LEG = "chain_leg"
COMPUTED_IN_PAGE = "computed_in_page"
NO_WRITER = "no_writer"

# r1628: a fifth state, and it is the same mistake one floor down from r1623. `sample_window`
# was the page's worst offender -- 13 sessions behind the headline -- and the audit printed it
# as if its numbers were priced on the bar 2026-10-26. They are not: that section measures two
# FIXED windows (2015-01-01..2019-12-31 on the pre-2020 universe, 2020-01-01..2026-10-26 on
# today's) and the date it carries is the END OF ITS OWN WINDOW, not a bar it failed to
# follow. "A window that ends here" and "a bar that stopped here" produce the same date and
# opposite actions: the first needs the whole window re-priced (minutes of engine), the second
# needs a leg re-run. So a section that publishes a window whose end equals the date it states
# is reported as window-bound -- and the reader is told what closing the gap would cost.
WINDOW_BOUND = "window_bound"
WINDOW_FIELDS = ("page_window", "window")

# r1629: naming the panel and its owner was half a finding. The four cash sections sat one
# session behind and every reader could see *who* owns the panel, but not whether the owner
# was still there -- and "the lane is slow" and "the machine that runs the lane stopped 17 h
# ago" print identically. This is r1159's law (a certification must name a responsible
# person AND that person's liveness) applied to a data panel instead of a lane envelope.
# 2 h is the same threshold r1159 uses: the loop writes every 5-10 min, so two hours of
# silence is a stopped lane rather than scheduling jitter.
HEARTBEAT_QUIET_H = 2.0
MACHINE_DIR = os.path.join(ROOT, "fleet", "machines")

# r2386: two sections sat off the page's headline bar and the sentence excused both with one
# clause ("it is the day each was scored on, not the page's fault"). They are opposite cases:
#   * `width_fit` was priced on the TICKET's decision row on purpose -- re-running its leg
#     re-reads the same row, so only a new ticket on a later bar can move it (design);
#   * `live_quote` is bm-a's single-writer face and bm-a has not written in hundreds of hours
#     -- on this host the leg is an honest no-op, so nothing but the writer coming back moves
#     it (a stopped writer).
# A section can say which one it is by declaring `pricing.mode` about itself (r1852: the
# producer states the fact on the object the reader opens). Only modes in this set are read as
# design; `engine` is deliberately NOT here -- r1627 already owns it as data debt.
BY_DESIGN_PRICING = {
    "ticket_row": "按票面那一行定价",
}
# The other half cannot be declared by the section (bm-a's face predates this audit and this
# host may not rewrite it), so the writer's identity is declared here, in one place, and
# cross-checked against the producer script's own guard by a selftest leg -- a map that drifts
# from the guard goes red instead of quietly naming the wrong machine.
LEG_WRITER_HOSTS = {
    "etf_book_live_quote": "bm-a",
}


def _guard_names_host(leg, host, root=None):
    """Does `scripts/<leg>.py` declare this host in its own single-writer guard?

    None when the script cannot be read (unknown, never a silent yes).
    """
    path = os.path.join(root or ROOT, "scripts", "%s.py" % leg)
    try:
        with open(path, encoding="utf-8") as fh:
            txt = fh.read()
    except OSError:
        return None
    return bool(re.search(r'!=\s*"%s"' % re.escape(str(host)), txt))


def writer_host_of(leg):
    """The machine that writes a leg's face, or None when nobody declared it."""
    return LEG_WRITER_HOSTS.get(str(leg))


def window_of(d):
    """The [start, end] window a section publishes (page_window first), or None."""
    if not isinstance(d, dict):
        return None
    for f in WINDOW_FIELDS:
        w = d.get(f)
        if isinstance(w, (list, tuple)) and len(w) == 2 and all(w):
            return [str(w[0])[:10], str(w[1])[:10]]
    return None


def page_computed_of(page_computed, key):
    """The page's own declaration for a self-computed section, or None."""
    if not isinstance(page_computed, dict):
        return None
    v = page_computed.get(str(key))
    return v if isinstance(v, dict) else None


def _parse_iso(v):
    """A timestamp as naive local datetime, or None -- never "now" for an unreadable one."""
    if not v:
        return None
    s = str(v).strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is not None:
        d = d.astimezone().replace(tzinfo=None)
    return d


def machine_heartbeat_age_h(machine, now=None, machine_dir=None):
    """Hours since the machine last wrote its own heartbeat; None when it cannot be read.

    A missing heartbeat file is UNKNOWN, not dead (r1159): this host can read another
    machine's file only when it happens to be in the shared tree, and "I could not read it"
    is not evidence about that machine.
    """
    if not machine:
        return None
    path = os.path.join(machine_dir or MACHINE_DIR, "%s.json" % str(machine))
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh) or {}
    except (OSError, ValueError):
        return None
    stamp = None
    for k in ("last_seen", "clock_read", "ts", "heartbeat_at"):
        stamp = _parse_iso(d.get(k))
        if stamp is not None:
            break
    if stamp is None:
        return None
    now = now or dt.datetime.now()
    return round((now - stamp).total_seconds() / 3600.0, 1)


def panel_write_age_h(stamp, now=None):
    """Hours since the panel file was last written; None when the page did not say."""
    d = _parse_iso(stamp)
    if d is None:
        return None
    return round(((now or dt.datetime.now()) - d).total_seconds() / 3600.0, 1)


def panel_debt(pc_rows, now=None, machine_dir=None):
    """One row per stalled panel: which sections hang off it, and whether its owner is alive.

    Only panels whose sections sit on the panel's OWN last bar are debt rows -- a section
    that fell behind a panel which already moved is a writer debt on the page, not upstream
    (that distinction is r1623's, and the two need different people).
    """
    out = {}
    for r in pc_rows:
        panel = r.get("panel")
        if not panel:
            continue
        # The rule lives here, not at the call site, so a second caller cannot hand this
        # function a row that fell behind a panel which already moved (r1375: one test,
        # one place). Those rows need the page's writer, not the panel's owner.
        if r.get("bar") and str(r["bar"])[:10] != str(r.get("panel_last_bar") or "")[:10]:
            continue
        rec = out.get(panel)
        if rec is None:
            machine = r.get("owner_machine")
            age = machine_heartbeat_age_h(machine, now=now, machine_dir=machine_dir)
            if age is None:
                state = "unknown"
            elif age > HEARTBEAT_QUIET_H:
                state = "quiet"
            else:
                state = "alive"
            rec = out[panel] = {"panel": panel,
                                "panel_last_bar": r.get("panel_last_bar"),
                                "panel_last_write": r.get("panel_last_write"),
                                "panel_write_age_h": panel_write_age_h(
                                    r.get("panel_last_write"), now=now),
                                "owner_machine": machine,
                                "owner_runner": r.get("owner_runner"),
                                "owner_heartbeat_age_h": age,
                                "owner_state": state,
                                "sections": []}
        rec["sections"].append(r.get("key"))
    return sorted(out.values(), key=lambda x: str(x.get("panel")))


def panel_debt_sentence(rows):
    """The reader's sentence: is this a late lane or a stopped one?"""
    parts = []
    for d in rows or []:
        who = d.get("owner_machine") or "属主未声明"
        runner = d.get("owner_runner")
        bits = ["`%s` 末行 %s" % (d.get("panel"), d.get("panel_last_bar") or "?")]
        if d.get("panel_write_age_h") is not None:
            bits.append("最后写入 %s 前" % _hours(d["panel_write_age_h"]))
        if d.get("owner_state") == "quiet":
            bits.append("属主 %s%s 自己的心跳停在 %s 前——是那条车道停了，不是页面慢"
                        % (who, ("（%s）" % runner) if runner else "",
                           _hours(d.get("owner_heartbeat_age_h"))))
        elif d.get("owner_state") == "alive":
            bits.append("属主 %s 的心跳还在（%s 前）——车道活着，只是这块面板还没推进到页头那根 bar"
                        % (who, _hours(d.get("owner_heartbeat_age_h"))))
        else:
            bits.append("读不到属主 %s 的心跳，无法判断它是停了还是只是慢——未知不等于死机"
                        % who)
        parts.append("；".join(bits))
    return "；".join(parts)


def _hours(h):
    try:
        return "%.1f h" % float(h)
    except (TypeError, ValueError):
        return "?"


def _days(cal=None):
    try:
        return [str(d)[:10] for d in CA.load_calendar(cal or CA.CAL_PATH)]
    except Exception:
        return []


def sessions_between(a, b, cal=None):
    """Sessions in (a, b]; 0 when b <= a (a face ahead of the page is not a lag)."""
    a, b = str(a)[:10], str(b)[:10]
    if not a or not b or b <= a:
        return 0
    days = _days(cal)
    if not days:
        # no calendar: fall back to a weekday count and let the caller see the unit
        n, d = 0, dt.date.fromisoformat(a)
        end = dt.date.fromisoformat(b)
        while d < end:
            d += dt.timedelta(days=1)
            if d.weekday() < 5:
                n += 1
        return n
    return sum(1 for x in days if a < x <= b)


def bar_of(d):
    if not isinstance(d, dict):
        return None, None
    for f in BAR_FIELDS:
        v = d.get(f)
        if v not in (None, "", "None"):
            return str(v)[:10], f
    for f in BAR_FIELDS_LOOSE:
        v = d.get(f)
        if isinstance(v, str) and _ISO_DAY.match(v):
            return v[:10], f
    # r1655: one level deeper, and only when the section agrees with itself about the day.
    days = _nested_dates(d)
    distinct = sorted({day for _, day in days})
    if len(distinct) == 1:
        path = next(p for p, day in days if day == distinct[0])
        return distinct[0], path or "nested"
    return None, None


def leg_names():
    """Names from the shared chain leg list, or [] when it cannot be imported.

    Imported, never copied: this list is already the single source (Tools/s6_chain_bma.py
    imports it the same way) and a second copy would drift exactly the way r1182 fixed.
    """
    try:
        p = os.path.join(ROOT, "Tools")
        if p not in sys.path:
            sys.path.insert(0, p)
        import s6_chain_bmc as canonical  # noqa: E402
        return [str(leg[0]) for leg in canonical.LEGS if leg]
    except Exception:
        return []


# A first cut matched leg NAMES only, and that printed `leg_split` as unproduced while
# `etf_book_leg_attribution` had been in the chain all along (r1135: the cheapest wrong
# answer is a confident false red). Source-text matching was tried next and was worse -- the
# page renderer and four consumer legs all mention `etf_book_lookahead_audit`, so a text
# match called a section produced by its own reader, and it still missed `leg_split`.
# What ships is a name match that says out loud it is only a name match, plus a hand-written
# alias table proven against the live leg list in the selftest -- a table can be checked, a
# heuristic cannot.
COMMON_STEMS = {"latest", "index", "status", "summary", "state", "today", "result"}
LEG_ALIASES = {"leg_split": ["etf_book_leg_attribution"],
               "sample_window": ["etf_book_spanning"],
               # r1850: the ladder section is copied off the capital face, whose leg is
               # named for the product family rather than the section -- the name match
               # could not see it and printed "no chain leg re-runs it" about a face that
               # had just been re-run.
               "futures_ladder": ["idx_fut_carry_capital"],
               # r1886: these two sections are COMPUTED inside the CEO page itself
               # (`futures_hedge_face` / `futures_hedge_tail_face`), so no face name can match
               # them -- the name probe printed "no chain leg re-runs it" about a section the
               # page leg rebuilds on every pass. Their bar stays on the futures panel's own
               # last bar, which is a data-lane lag (11-19 today), not a missing writer.
               "futures_hedge": ["etf_book_ceo_page"],
               "futures_hedge_tail": ["etf_book_ceo_page"],
               # r2122: the k-gap section's face is named `etf_book_k_gap` while the section
               # key is `k_gap` -- five characters, below MIN_NAME_FOR_MATCH, so the name
               # probe could never see it and the section read "no chain leg re-runs it"
               # about a face the chain now re-runs every pass.
               "k_gap": ["etf_book_k_gap"],
               # r2166: `bets` and `derisk` are the two sections the smoke leg has been
               # naming as "behind the page and no chain leg re-runs it". Both faces have
               # producers on the chain already (`etf_book_bets_face`, `derisk_rule`), but
               # their section keys are 4 and 6 characters -- below MIN_NAME_FOR_MATCH --
               # so the name probe could never see either. The match is a name, so the
               # names are written down here and the selftest holds every alias against the
               # live leg list (L21).
               "bets": ["etf_book_bets_face"],
               "derisk": ["derisk_rule"],
               # r2371: the two sections the smoke leg kept naming. `carry_regime` reads
               # results/etf_book_return_regime.json, whose chain leg is
               # `etf_book_return_regime` -- the section key says "carry", the leg says
               # "return", so the name probe saw nothing. `research_arc` is COMPUTED inside
               # the CEO page (`etf_book_production.research_exhaustion()`), the r1886 case:
               # no face name can match a section the page leg rebuilds on every pass, and
               # its bar follows the payloads it rolls up (a data lag), not a missing writer.
               "carry_regime": ["etf_book_return_regime"],
               "research_arc": ["etf_book_ceo_page"],
               # r2583: the roster section reads results/lane_roster_disk_audit.json, whose
               # legs are named `lane_roster_disk_audit[_pre_page]` -- the section key says
               # "roster_audit", the leg says "roster_disk_audit", so the probe (and the
               # 8-char floor) could never pair them and the smoke leg kept asking for a
               # writer that has been on the chain since r1725/r2441.
               "roster_audit": ["lane_roster_disk_audit",
                                "lane_roster_disk_audit_pre_page"]}


def probes_for(key, section):
    """Names a leg would have to carry to be this section's by name."""
    out = [str(key).lower()]
    art = section.get("artifact")
    if isinstance(art, str) and art:
        stem = os.path.splitext(os.path.basename(art.replace("\\", "/")))[0].lower()
        if stem not in COMMON_STEMS:
            out.append(stem)
    return [p for p in out if len(p) >= MIN_NAME_FOR_MATCH]


def guarded_by(key, section, legs):
    """Chain legs whose NAME matches this section (aliases included), or None if unaskable.

    None (leg list unavailable) is not [] (nothing matches) -- r98/r1159: a face we could
    not read must not print as a clean one.
    """
    if not legs:
        return None
    probes = probes_for(key, section)
    out = {str(l) for l in legs if any(p in str(l).lower() for p in probes)}
    out.update(LEG_ALIASES.get(str(key), []))
    return sorted(out)


def headline_bar(doc):
    for f in HEADLINE_FIELDS:
        v = (doc or {}).get(f)
        if v not in (None, "", "None"):
            return str(v)[:10], f
    return None, None


def section_bars(doc, cal=None, legs=None, now=None, machine_dir=None):
    """Every top-level section that carries a date, plus the count of those that do not."""
    head, head_field = headline_bar(doc)
    if legs is None:
        legs = leg_names()
    page_computed = (doc or {}).get("page_computed") or {}
    rows, unknown, mixed_undated = [], [], {}
    by_design, stamp_missing = [], []
    for k, v in (doc or {}).items():
        if k in ("page_computed",):      # r1623: provenance面, not a dated section
            continue
        if not isinstance(v, dict):
            continue
        b, f = bar_of(v)
        # r2386: a section that declares it is priced on a fixed input names the day its
        # NUMBERS come from, and that day wins over the panel bar it happens to stand on.
        # `width_fit` kept printing `evidence_cutoff` = the panel's last bar while every
        # number in it was read off the ticket's 2026-11-11 row -- the section looked fresh
        # and its contents were two weeks old (r1788 family: the date must come from the face
        # that priced the numbers).
        _pr = v.get("pricing") if isinstance(v.get("pricing"), dict) else None
        _pon = str(_pr.get("on_bar"))[:10] if _pr and _pr.get("on_bar") else None
        if (_pr and _pr.get("mode") in BY_DESIGN_PRICING
                and _pr.get("reprices_bar") is False and _pon):
            b, f = _pon, "pricing.on_bar"
        if b is None:
            unknown.append(k)
            conf = nested_conflicts(v)
            if conf:
                mixed_undated[k] = conf
                continue
            # r1656: split the bucket by cause. Only an enum the section declares itself can
            # exempt it; a typo'd or invented reason stays in stamp_missing (r98: never let
            # an unreadable claim pass as a clean one).
            _reason = v.get("no_bar_reason")
            if isinstance(_reason, str) and _reason in NO_BAR_REASONS:
                by_design.append({"key": k, "reason": _reason})
            else:
                stamp_missing.append(k)
            continue
        g = guarded_by(k, v, legs)
        pc = page_computed_of(page_computed, k)
        win = window_of(v)
        if g:
            prov = CHAIN_LEG
        elif g == [] and pc is not None:
            prov = COMPUTED_IN_PAGE
        elif g == []:
            prov = NO_WRITER
        else:
            prov = None      # leg list unreadable: claim nothing (r98/r1159)
        # r1628: the date IS the end of the section's own window -- a fixed-window study, not
        # a bar that stopped following the page. Checked before the table is printed; the
        # guarded_by list stays as it is (the table still shows who mentions it).
        window_bound = bool(win and str(win[1])[:10] == str(b)[:10])
        rows.append({"key": k, "bar": b, "field": f,
                     "lag_sessions": sessions_between(b, head, cal) if head else None,
                     "ahead_of_headline": bool(head and b > head),
                     "guarded_by": g, "provenance": prov,
                     "window": win, "window_bound": window_bound,
                     "pricing_mode": ((v.get("pricing") or {}).get("mode")
                                      if isinstance(v.get("pricing"), dict) else None),
                     "refresh_reprices": ((v.get("pricing") or {}).get("reprices_bar")
                                          if isinstance(v.get("pricing"), dict) else None),
                     "panel": (pc or {}).get("panel"),
                     "panel_last_bar": (pc or {}).get("panel_last_bar"),
                     "panel_last_write": (pc or {}).get("panel_last_write"),
                     "owner_machine": (pc or {}).get("owner_machine"),
                     "owner_runner": (pc or {}).get("owner_runner"),
                     "panel_owner": (pc or {}).get("owner_lane")})
    hist = {}
    for r in rows:
        hist[r["bar"]] = hist.get(r["bar"], 0) + 1
    # r1294: "off the headline" is not the same as "behind the headline". The bucket
    # used to hold both, so once the repo and five-member lanes caught up to 2026-11-13
    # while the book itself still priced 2026-11-12, four sections were listed as lagging
    # when they were the freshest numbers on the page -- and the smoke leg that pins
    # "off-headline means older" went red for saying the truth. Split the two, and let the
    # sentence name both directions: a section can be AHEAD of the book, which is a
    # different reading hazard ("do not subtract these two numbers") from being stale.
    behind = [r for r in rows if head and r["bar"] < head]
    behind.sort(key=lambda r: (r["bar"], r["key"]))
    ahead = [r for r in rows if head and r["bar"] > head]
    ahead.sort(key=lambda r: (r["bar"], r["key"]))
    pc_rows = [r for r in behind if r.get("provenance") == COMPUTED_IN_PAGE]
    # Two very different states inside COMPUTED_IN_PAGE: the section sits exactly on its
    # panel's last bar (the panel is the thing that stopped), or the panel has a newer bar
    # and the section did not move (a real writer debt behind a page-computed face).
    pc_on_tail = [r for r in pc_rows
                  if r.get("panel_last_bar") and r["bar"] == str(r["panel_last_bar"])[:10]]
    nw_rows = [r for r in behind if r.get("provenance") == NO_WRITER]
    # r1628: window-bound sections are counted, but they are NOT the worst lag: their lag is
    # measured from the end of a window they state, so it can never shrink without re-pricing
    # the window (see WINDOW_BOUND above).
    wb_rows = [r for r in behind if r.get("window_bound")]
    # r1627: a leg whose NAME matches says "something mentions this", not "something can move
    # it". The width family is re-aggregated every chain cycle from eleven engine-priced arm
    # faces, so it sat four sessions behind the book while the audit counted it as guarded --
    # a section declared by its own face as engine-priced with a non-repricing leg is data
    # debt, and a reader has to be told that instead of "the page is not at fault".
    eg_rows = [r for r in behind
               if r.get("pricing_mode") == "engine" and r.get("refresh_reprices") is False]
    # r2386: before anyone is called late, ask whether the date was an input. A section that
    # declares a design pricing mode (and says its leg does not reprice the bar) cannot be
    # moved by re-running the leg, so filing it as a lag sends the reader after a cure that
    # does not exist.
    bd_priced = [r for r in behind
                 if r.get("pricing_mode") in BY_DESIGN_PRICING
                 and r.get("refresh_reprices") is False]
    # Everything else behind that has a named writer host: is that host still writing? The
    # difference between "slow lane" and "the machine that writes it stopped" is the same one
    # r1629 drew for panels, one floor up.
    wr_rows = []
    for r in behind:
        if r in bd_priced or r.get("provenance") != CHAIN_LEG:
            continue
        for leg in (r.get("guarded_by") or []):
            host = writer_host_of(leg)
            if not host:
                continue
            age = machine_heartbeat_age_h(host, now=now, machine_dir=machine_dir)
            if age is None:
                state = "unknown"
            elif age > HEARTBEAT_QUIET_H:
                state = "quiet"
            else:
                state = "alive"
            wr_rows.append({"key": r.get("key"), "leg": leg, "host": host,
                            "bar": r.get("bar"), "state": state,
                            "heartbeat_age_h": age})
            break
    # r1629: computed once -- two calls would each take their own wall clock and print an
    # age the rows beside them do not carry.
    debt = panel_debt(pc_on_tail, now=now, machine_dir=machine_dir) if legs else None
    return {
        "headline_bar": head,
        "headline_field": head_field,
        "sections": rows,
        "by_key": {r["key"]: r["bar"] for r in rows},
        "unknown_sections": unknown,
        # r1656: the undated bucket, split so it is actionable: sections that can never carry
        # a bar (declared by the section itself) vs sections that owe one.
        "n_no_bar_by_design": len(by_design),
        "no_bar_by_design": by_design,
        "n_stamp_missing": len(stamp_missing),
        "stamp_missing": stamp_missing,
        # r1655: "no date" and "two dates" are different readings and different actions --
        # the first asks for a stamp, the second asks which world the section was priced on.
        "n_undated_mixed": len(mixed_undated),
        "undated_mixed": mixed_undated,
        "n_sections": len(rows),
        "n_on_headline": len(rows) - len(behind) - len(ahead),
        "bars": dict(sorted(hist.items(), reverse=True)),
        "n_off_headline": len(behind),
        "off_headline": behind,
        "n_ahead_of_headline": len(ahead),
        "ahead_of_headline": ahead,
        "ahead_keys": [r["key"] for r in ahead],
        "oldest": min(hist) if hist else None,
        "max_lag_sessions": max([r["lag_sessions"] or 0 for r in rows] or [0]),
        "n_unguarded": (None if not legs else
                        sum(1 for r in behind if r.get("guarded_by") == [])),
        "unguarded": (None if not legs else
                      [r["key"] for r in behind if r.get("guarded_by") == []]),
        "n_page_computed": (None if not legs else len(pc_rows)),
        "page_computed": (None if not legs else [r["key"] for r in pc_rows]),
        "page_computed_on_panel_tail": (None if not legs else [r["key"] for r in pc_on_tail]),
        "page_computed_debt": debt,
        "page_computed_debt_sentence": (panel_debt_sentence(debt) or None) if debt else None,
        "page_computed_panels": (None if not legs else
                                 sorted({"%s（%s，末行 %s）" % (r.get("panel") or "?",
                                                              r.get("panel_owner") or "属主未声明",
                                                              r.get("panel_last_bar") or "?")
                                         for r in pc_rows})),
        "n_no_writer": (None if not legs else len(nw_rows)),
        "no_writer": (None if not legs else [r["key"] for r in nw_rows]),
        "n_engine_priced": (None if not legs else len(eg_rows)),
        "engine_priced": (None if not legs else [r["key"] for r in eg_rows]),
        "n_window_bound": len(wb_rows),
        "window_bound": [r["key"] for r in wb_rows],
        # r2386: the two causes that the sentence used to fold into one excuse.
        "n_priced_by_design": len(bd_priced),
        "priced_by_design": [{"key": r["key"], "mode": r.get("pricing_mode"),
                              "on_bar": r.get("bar"),
                              "basis": BY_DESIGN_PRICING.get(r.get("pricing_mode"))}
                             for r in bd_priced],
        # only the two stable fields are published; the hour count lives in the sentence, so a
        # drifting clock does not make the face disagree with itself.
        "n_writer_quiet": sum(1 for w in wr_rows if w["state"] == "quiet"),
        "writer_quiet": [{"key": w["key"], "leg": w["leg"], "host": w["host"],
                          "bar": w["bar"]}
                         for w in wr_rows if w["state"] == "quiet"],
        "writers": wr_rows,
    }


def undated_split_sentence(sb):
    """One line about the undated bucket, split by cause (r1656).

    Empty when nothing is undated -- a template that always prints "the remaining 0
    sections..." is the same defect as an empty lag bucket printed as a reading."""
    byd = sb.get("no_bar_by_design") or []
    miss = sb.get("stamp_missing") or []
    parts = []
    if byd:
        parts.append("%d 节按设计没有 bar（%s）——它们本来就不量某一天，催它们补日期是催不动的事"
                     % (len(byd),
                        "、".join("%s=%s" % (x.get("key"), NO_BAR_REASON_TXT.get(x.get("reason"),
                                                                              x.get("reason")))
                                 for x in byd[:4])))
    if miss:
        parts.append("%d 节欠一个日期（%s）——这一桶才是可以催的"
                     % (len(miss), "、".join(miss[:6]) + ("等" if len(miss) > 6 else "")))
    if not parts:
        return ""
    return "；".join(parts) + "。"


def single_undated_sentence(sb):
    """The sentence for a page whose dated sections all sit on one bar (r1656).

    Two readings, two sentences: a bucket that will never carry a bar must not be told it
    "cannot be verified which day it counts to" -- that invites a chase nobody can finish."""
    und = sb.get("unknown_sections") or []
    byd, miss = sb.get("no_bar_by_design") or [], sb.get("stamp_missing") or []
    _names = "、".join(und[:8]) + ("等" if len(und) > 8 else "")
    if und and byd and not miss:
        return ("页面声明的 %s 就是它全部 %d 个带日期的节的 bar；另有 %d 节（%s）按设计就没有"
                " bar——它们不是测量（%s），既不欠日期，也没有「算到哪天」这回事。"
                % (sb.get("headline_bar"), sb.get("n_sections"), len(und), _names,
                   "、".join("%s=%s" % (x.get("key"),
                                        NO_BAR_REASON_TXT.get(x.get("reason"), x.get("reason")))
                             for x in byd[:4])))
    return ("页面声明的 %s 就是它全部 %d 个带日期的节的 bar；另有 %d 节（%s）不带任何日期"
            "字段——无法核验它们算到哪天，也不把它们猜成同一天。%s"
            % (sb.get("headline_bar"), sb.get("n_sections"), len(und), _names,
               undated_split_sentence(sb)))


def _paths(page=None, jsonp=None):
    """(page md, page json) for the page the pointer names, else the newest pair on disk.

    An explicitly named json is used as given -- a caller probing a page that does not exist
    must get NO_PAGE, not this repository's newest page (the same trap as a leg that opens
    `today.md` and reads yesterday's absence as a defect).
    """
    if jsonp:
        return page or (jsonp[:-5] + ".md"), jsonp
    if page:
        return page, page[:-3] + ".json"
    try:
        with open(LATEST, encoding="utf-8") as fh:
            ptr = json.load(fh) or {}
        md = os.path.join(ROOT, ptr.get("page") or "")
        js = os.path.join(ROOT, ptr.get("json") or "")
        if os.path.exists(md) and os.path.exists(js):
            return md, js
    except Exception:
        pass
    cands = sorted(__import__("glob").glob(os.path.join(PAGE_DIR, "LIVE-BOOK-*.json")))
    if not cands:
        return None, None
    js = cands[-1]
    return js[:-5] + ".md", js


def assess(page=None, jsonp=None, cal=None, legs=None, now=None, machine_dir=None):
    md, js = _paths(page, jsonp)
    face = {"script": "scripts/live_book_section_bars.py",
            "ts": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "page": {"path": None if md is None else os.path.relpath(md, ROOT).replace(os.sep, "/"),
                     "json": None if js is None else os.path.relpath(js, ROOT).replace(os.sep, "/")},
            "verdict": NO_PAGE, "sentence": "", "evidence_cutoff": None}
    if js is None or not os.path.exists(js):
        face["sentence"] = "磁盘上没有 CEO 页面，" + NO_PAGE
        return face
    try:
        with open(js, encoding="utf-8") as fh:
            doc = json.load(fh) or {}
    except Exception as e:
        face["sentence"] = "页面 JSON 打不开（%r），不能替它说话" % (e,)
        return face
    sb = section_bars(doc, cal, legs, now=now, machine_dir=machine_dir)
    face.update({k: sb[k] for k in ("headline_bar", "headline_field", "n_sections",
                                    "n_on_headline", "unknown_sections", "bars",
                                    "n_off_headline", "off_headline", "oldest",
                                    "max_lag_sessions", "by_key", "n_unguarded",
                                    "unguarded", "n_page_computed", "page_computed",
                                    "page_computed_on_panel_tail", "page_computed_panels",
                                    "page_computed_debt", "page_computed_debt_sentence",
                                    "n_no_writer", "no_writer",
                                    "n_engine_priced", "engine_priced",
                                    "n_ahead_of_headline", "ahead_of_headline",
                                    "ahead_keys", "n_undated_mixed", "undated_mixed",
                                    "n_no_bar_by_design", "no_bar_by_design",
                                    "n_stamp_missing", "stamp_missing",
                                    "n_window_bound", "window_bound",
                                    "n_priced_by_design", "priced_by_design",
                                    "n_writer_quiet", "writer_quiet", "writers")})
    _mix = sb.get("undated_mixed") or {}
    _mix_txt = ""
    if _mix:
        _mix_txt = ("；其中 %d 节自己就带着两根以上的日期（%s）——"
                    "它们不是「没写日期」，是写了两天的数，本面不替它们挑一天"
                    % (len(_mix), "、".join("%s：%s" % (k, "/".join(v.get("dates") or []))
                                           for k, v in list(_mix.items())[:4])))
    face["evidence_cutoff"] = sb["headline_bar"]
    if sb["headline_bar"] is None:
        face["verdict"] = NO_HEADLINE
        face["sentence"] = ("页面没有声明任何一根 bar（%d 节里 %d 节带日期），"
                            "所以「这一页是哪一天的」无法确认。" %
                            (sb["n_sections"], sb["n_sections"] - len(sb["unknown_sections"])))
    elif (sb["n_off_headline"] == 0 and not sb.get("n_ahead_of_headline")
          and not sb["unknown_sections"]):
        face["verdict"] = SINGLE
        face["sentence"] = ("页面声明的 %s 就是它全部 %d 节的 bar——"
                            "下面每个数都是这一天的。" % (sb["headline_bar"], sb["n_sections"]))
    elif sb["n_off_headline"] == 0 and not sb.get("n_ahead_of_headline"):
        # r1653: every dated section sits on the headline bar; what is left is a bucket of
        # sections with no date at all. Calling that MIXED made the page refute the word it
        # was given (47 of 47 on one day), and "mixed" sends the reader hunting a lag that
        # does not exist. The unverifiable bucket is the finding; it is named, not guessed.
        face["verdict"] = SINGLE_UNDATED
        face["sentence"] = single_undated_sentence(sb) + _mix_txt
    else:
        # r1316: one branch, two findings. Nothing behind the headline but a section ahead
        # of it is the reverse of a lag -- MIXED is literally true ("this page mixes bars")
        # yet every reader, and the leg that demands MIXED have a lag behind it, takes it to
        # mean someone is behind. The sentence below already names both directions; only the
        # word was lying.
        face["verdict"] = (AHEAD if (sb["n_off_headline"] == 0
                                     and sb.get("n_ahead_of_headline")) else MIXED)
        # r1628: the worst lag must not be a section whose date is the end of its own window
        # (it would name the one row that cannot shrink by re-running a leg).
        _lagged = [r for r in (sb["off_headline"] or []) if not r.get("window_bound")]
        worst = max(_lagged, key=lambda r: r["lag_sessions"] or 0) if _lagged else None
        oldest_lagged = min([r["bar"] for r in _lagged]) if _lagged else sb["oldest"]
        # r1294: an empty bucket is not a reading. When nothing lags, the sentence must not
        # print "the remaining 0 sections are not on this day" -- that is a template talking.
        _behind_txt = ""
        if sb["n_off_headline"]:
            _behind_txt = ("其余 %d 节不在这一天（最旧停在 %s%s），"
                           % (sb["n_off_headline"], oldest_lagged,
                              ("（最差 %s 落后 %d 个交易日）"
                               % (worst["key"], worst["lag_sessions"])
                               if worst and worst["lag_sessions"] else "")))
        face["sentence"] = (
            "页面头部写着按 %s 定价，但 %d 个带日期的节里只有 %d 节真在这一天；"
            "%s另外 %d 节根本没有日期——"
            "它们不是同一根 bar 上的数，读的时候不能互相加减。%s"
            % (sb["headline_bar"], sb["n_sections"], sb["n_on_headline"],
               _behind_txt, len(sb["unknown_sections"]), undated_split_sentence(sb)))
        # r1294: the other direction. A section can sit on a NEWER bar than the one the book
        # is priced on -- its own lane moved and the book's board did not. That is stale in
        # reverse and equally not addable, so it is named, with its newest bar.
        if sb.get("n_ahead_of_headline"):
            _ah = sb.get("ahead_of_headline") or []
            face["sentence"] = (face["sentence"] or "") + (
                "反过来有 %d 节比页头更新（%s 已到 %s）：它们读的车道已经走完当天，"
                "而这本书自己的面板还停在前一根 bar 上——"
                "这两组数同样不能相减，也不能拿新的那组去替这本书定价。"
                % (len(_ah), "、".join([r["key"] for r in _ah][:6]),
                   max([r["bar"] for r in _ah])))
        if sb.get("n_unguarded") is not None and sb["n_off_headline"]:
            n_leg = sb["n_off_headline"] - sb["n_unguarded"]
            parts = ["这 %d 节里，%d 节的产物有同名链腿在守" % (sb["n_off_headline"], n_leg)]
            if sb.get("n_page_computed"):
                pc = sb["page_computed"]
                tail = sb.get("page_computed_on_panel_tail") or []
                if len(tail) == len(pc):
                    parts.append(
                        "%d 节（%s）是这一页每次生成时自己重算的，停的正是它读的那块面板的最后一天：%s"
                        "——落后的是那块面板，不是没人重跑这节"
                        % (len(pc), ", ".join(pc[:6]),
                           "、".join((sb.get("page_computed_panels") or [])[:2])))
                    # r1629: "the panel is the thing that stopped" is not a finding until it
                    # says whether the machine that writes the panel is still there.
                    _debt = sb.get("page_computed_debt") or []
                    if _debt:
                        parts.append(sb.get("page_computed_debt_sentence")
                                     or panel_debt_sentence(_debt))
                else:
                    parts.append(
                        "%d 节（%s）是这一页自己重算的，其中 %d 节坐在面板末行上、"
                        "%d 节面板已经有了新 bar 它还停在原处"
                        % (len(pc), ", ".join(pc[:6]), len(tail), len(pc) - len(tail)))
            if sb.get("n_no_writer"):
                parts.append("%d 节（%s）没有任何一条链腿重跑过它们——那是这一页真正的缺口"
                             % (sb["n_no_writer"], ", ".join((sb["no_writer"] or [])[:6])))
            if sb.get("n_engine_priced"):
                parts.append("%d 节（%s）的日期是引擎跑出来的，守它的腿只把旧面重新汇总、不会"
                             "重新定价——它们的落后是数据债，链上再跑多少轮也不会自己追上来"
                             % (sb["n_engine_priced"], ", ".join((sb["engine_priced"] or [])[:6])))
            # r2386: the two causes the old blanket clause folded together. Splitting them is
            # the whole point: one section cannot be moved by re-running its leg, the other
            # can only be moved by a machine that has stopped writing.
            if sb.get("n_priced_by_design"):
                _bd = sb.get("priced_by_design") or []
                parts.append(
                    "%d 节（%s）的日期是它自己的定价输入（%s），重跑守它的腿读的还是同一行——"
                    "要它站到页头那根 bar 上，得换一张更晚决策日的票面，不是催它重算"
                    % (len(_bd), "、".join("%s 停在 %s" % (b["key"], b.get("on_bar") or "?")
                                          for b in _bd[:4]),
                       "、".join(sorted({b.get("basis") or str(b.get("mode"))
                                        for b in _bd}))))
            if sb.get("n_writer_quiet"):
                _wq = sb.get("writer_quiet") or []
                _ages = {w["key"]: w.get("heartbeat_age_h")
                         for w in (sb.get("writers") or [])}
                parts.append(
                    "%d 节（%s）停在原处是因为写它的机器早就不写了：%s——本机跑这条腿只是诚实空转，"
                    "面不会自己前进，写者回来之前这一节就该按旧数读"
                    % (len(_wq),
                       "、".join(b["key"] for b in _wq[:4]),
                       "、".join("%s 的写者是 %s（本机心跳静默 %s）"
                                % (b["key"], b.get("host"), _hours(_ages.get(b["key"])))
                                for b in _wq[:3])))
            if sb.get("n_window_bound"):
                _wb = [r for r in (sb["off_headline"] or []) if r.get("window_bound")]
                _txt = "、".join("%s（%s 至 %s）" % (r["key"], (r.get("window") or ["?", "?"])[0],
                                                  (r.get("window") or ["?", "?"])[1])
                                for r in _wb[:3])
                parts.append("另外 %d 节 %s 讲的是一整段固定窗口，它印的日期就是那段窗口自己的终点，"
                             "不是某一根 bar 没跟上——要它站到页头那根 bar 上，等于把整段窗口"
                             "重新定价一遍" % (len(_wb), _txt))
            if len(parts) > 1:
                face["sentence"] += "；".join(parts) + "。"
            elif not sb["n_unguarded"]:
                face["sentence"] += ("这 %d 节的产物各自都有同名链腿在守，"
                                     "停在原来的 bar 是它们各自被评分的那一天，不是页面的错。" %
                                     sb["n_off_headline"])
            if _mix_txt:
                face["sentence"] = face["sentence"].rstrip("。") + _mix_txt + "。"
    return face


def ticket_lines(face):
    """What the sheet prints: the headline, the sentence, the sections that are not on it."""
    L = []
    if not face or face.get("verdict") == NO_PAGE:
        L.append("页面逐节 bar：**磁盘上没有页面**，无可核对。")
        return L
    if face.get("sentence"):
        L.append("%s" % face["sentence"].rstrip("。") + "。")
        L.append("")
    L.append("页面逐节 bar：头部声明 **%s**，%d 个带日期的节里 **%s** 节在这一天，"
             "其余 %s 节在别的 bar 上%s。" %
             (face.get("headline_bar"), face.get("n_sections"), face.get("n_on_headline"),
              face.get("n_off_headline"),
              ("（其中 %s 节比页头新）" % face.get("n_ahead_of_headline")
               if face.get("n_ahead_of_headline") else "")))
    if face.get("off_headline"):
        rows = face["off_headline"]
        L.append("")
        L.append("| 节 | 它停在哪根 bar | 落后（交易日） | 守它的链腿 |")
        L.append("|---|---|---|---|")
        _bd_keys = {b.get("key") for b in (face.get("priced_by_design") or [])}
        _wq_host = {w.get("key"): w.get("host") for w in (face.get("writer_quiet") or [])}
        for r in rows[:12]:
            g = r.get("guarded_by")
            if r["key"] in _bd_keys:
                cell = "按票面定价（不随 bar 走）"
            elif r["key"] in _wq_host:
                cell = "写者 %s 已停写" % _wq_host[r["key"]]
            elif r.get("window_bound"):
                _w = r.get("window") or ["?", "?"]
                cell = "窗口段（%s 至 %s）" % (_w[0], _w[1])
            elif g is None:
                cell = "未核验"
            elif g:
                cell = "、".join(g[:2])
            elif r.get("provenance") == COMPUTED_IN_PAGE:
                cell = "页内重算（%s 末行 %s）" % (r.get("panel") or "?", r.get("panel_last_bar") or "?")
            else:
                cell = "**没有**"
            L.append("| %s | %s | %s | %s |" % (r["key"], r["bar"], r.get("lag_sessions"), cell))
        if len(rows) > 12:
            L.append("| …其余 %d 节 | | | |" % (len(rows) - 12))
        L.append("")
        L.append("「守它的链腿」是按名字匹配的链清单（腿名含该节的名字或产物名），"
                 "只回答「有没有一条腿会重跑它」，不回答那条腿上次过没过——"
                 "这两件事在页面上一向是两个错。"
                 "标着「页内重算」的节不是没腿跑：这一页每次生成都把它们算一遍，"
                 "它们停在那天是因为下面那块面板只到那天，动作在上游数据车道，不在本页。"
                 "标着「窗口段」的节也不是没更新：它本来就是按一整段固定窗口量的，"
                 "印的那个日期是窗口的终点，要它跟上页头只能把整段窗口重算一遍（那是引擎的活，不是链腿的活）。"
                 "标着「按票面定价」的节永远不会跟着 bar 走：它的日期是它被定价时用过的那一行票面，"
                 "重跑一条腿读的还是同一行，换日要换票面。"
                 "标着「写者 X 已停写」的节是另一回事：腿在，写它的机器不在——本机跑这条腿只是诚实空转，"
                 "要它前进得等写者回来或明确接管，催本机重跑没有用。"
                 "印「没有」的那几节，才是这一页真正的缺口。")
    if face.get("ahead_of_headline"):
        rows = face["ahead_of_headline"]
        L.append("")
        L.append("| 节 | 它已经走到哪根 bar | 比页头新（交易日） |")
        L.append("|---|---|---|")
        for r in rows[:12]:
            _d = None
            if face.get("headline_bar"):
                try:
                    _d = (dt.date.fromisoformat(str(r.get("bar")))
                          - dt.date.fromisoformat(str(face["headline_bar"]))).days
                except Exception:
                    _d = None
            L.append("| %s | %s | %s |" % (r["key"], r["bar"], _d))
        if len(rows) > 12:
            L.append("| …其余 %d 节 | | |" % (len(rows) - 12))
        L.append("")
        L.append("这几节比页头**新**：它们读的车道已经跑完当天，而这本书自己的日线面板还停在页头那根 bar 上。"
                 "所以它们不是「落后」，是**另一个方向的不一致**——同样不能与页头上的数相加减，"
                 "也不能拿它们去替这本书定价（书的 bar 由书自己的面板决定，升级要等那条车道到货）。")
    if face.get("unknown_sections"):
        L.append("")
        L.append("这 %d 节没有任何日期字段，本面**不替它们认领**任何一根 bar：%s。"
                 % (len(face["unknown_sections"]), ", ".join(face["unknown_sections"][:12])))
        # r1656: the bucket is actionable only once it says which halves will never move.
        _byd = face.get("no_bar_by_design") or []
        _miss = face.get("stamp_missing") or []
        if _byd:
            L.append("")
            L.append("其中 %d 节按设计就不该有 bar（%s）——它们不是测量："
                     % (len(_byd), "、".join(x.get("key") for x in _byd[:8])))
            for _x in _byd[:8]:
                L.append("- %s：%s" % (_x.get("key"),
                                       NO_BAR_REASON_TXT.get(_x.get("reason"), _x.get("reason"))))
        if _miss:
            L.append("")
            L.append("另外 %d 节是真的欠一个日期（%s）——这一桶可以催，也能被催掉。"
                     % (len(_miss), ", ".join(_miss[:8])))
        _mix = face.get("undated_mixed") or {}
        if _mix:
            L.append("")
            L.append("其中 %d 节其实写了两根以上的日期——本面不挑，把两天的出处照抄在这里：%s。"
                     % (len(_mix), "；".join("%s（%s）" % (k, "、".join(v.get("where") or []))
                                            for k, v in list(_mix.items())[:6])))
    return L


def run():
    face = assess()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    md = ["# CEO 页面：这一页是哪一天的（r1533）", "",
          "*由 `scripts/live_book_section_bars.py` 生成；判据见文件头。*", ""] \
        + ticket_lines(face) + [""]
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))
    print("[live_book_section_bars] %s | %s | %s" %
          (face["verdict"], face.get("headline_bar"), face.get("sentence")[:120]))
    print("[live_book_section_bars] wrote %s" % os.path.relpath(OUT, ROOT).replace(os.sep, "/"))
    return 0


def check():
    if not os.path.exists(OUT):
        print("[check] %s missing" % os.path.relpath(OUT, ROOT))
        return 2
    with open(OUT, encoding="utf-8") as fh:
        pub = json.load(fh) or {}
    fresh = assess()
    diffs = []
    for k in ("verdict", "headline_bar", "n_sections", "n_off_headline", "oldest",
              "max_lag_sessions", "by_key", "unknown_sections", "n_page_computed",
              "no_writer", "n_engine_priced", "engine_priced",
              "n_undated_mixed", "undated_mixed",
              "n_no_bar_by_design", "no_bar_by_design",
              "n_stamp_missing", "stamp_missing",
              "n_window_bound", "window_bound",
              # r2386: keys only -- the hour counts behind them live in `writers`/sentence,
              # which are deliberately not compared (r1629 precedent: a drifting clock is not
              # a disagreement between the face and the page).
              "n_priced_by_design", "priced_by_design",
              "n_writer_quiet", "writer_quiet"):
        if pub.get(k) != fresh.get(k):
            diffs.append("%s published=%r fresh=%r" % (k, pub.get(k), fresh.get(k)))
    if diffs:
        print("[check] NONZERO " + "; ".join(diffs)[:400])
        return 1
    print("[check] CHECK_OK verdict=%s headline=%s off=%d unknown=%d"
          % (fresh["verdict"], fresh.get("headline_bar"), fresh.get("n_off_headline", 0),
             len(fresh.get("unknown_sections") or [])))
    return 0


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    mixed = {"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-10",
             "sleeve_gate": {"evidence_cutoff": "2026-11-10"},
             "entry_gate": {"evidence_cutoff": "2026-11-06", "panel_last_bar": "2026-11-06"},
             "cost_tape": {"evidence_cutoff": "2026-10-30"},
             "capital_cny": 100000, "n_hold": 5}
    sb = section_bars(mixed, legs=[])
    leg("L1 a page whose sections sit on three bars names both off-headline sections",
        sb["headline_bar"] == "2026-11-10" and sb["n_off_headline"] == 2)
    leg("L2 the histogram counts sections, not fields", sum(sb["bars"].values()) == sb["n_sections"] == 3)
    leg("L3 the oldest section is named", sb["oldest"] == "2026-10-30")
    leg("L4 lag is counted forward from the section to the headline",
        [r["lag_sessions"] for r in sb["off_headline"] if r["key"] == "entry_gate"][0] >= 1)
    leg("L5 a scalar section is not a section (headline fields are not audited against themselves)",
        all(r["key"] not in ("priced_bar", "evidence_cutoff", "capital_cny") for r in sb["sections"]))

    single = {"priced_bar": "2026-11-10", "a": {"evidence_cutoff": "2026-11-10"},
              "b": {"panel_last_bar": "2026-11-10"}}
    leg("L6 one bar everywhere is PAGE_ON_ONE_BAR",
        section_bars(single, legs=[])["n_off_headline"] == 0)

    undated = {"priced_bar": "2026-11-10", "a": {"evidence_cutoff": "2026-11-10"},
               "z": {"sentence": "no date here"}}
    leg("L7 an undated section is named, never assumed to share the headline",
        section_bars(undated, legs=[])["unknown_sections"] == ["z"])

    leg("L7b the sections on the headline plus the ones off it are all the dated sections",
        sb["n_on_headline"] + sb["n_off_headline"] + sb["n_ahead_of_headline"]
        == sb["n_sections"] == 3
        and sb["n_on_headline"] == 1)

    # r1655: two sections on the live page state their day one level down (`priced_faces`
    # under each paper, `research_arc` per case) and were filed as undated. The scan reads
    # by value shape, adopts a day only when the section agrees with itself, and prints the
    # paths when it does not.
    _nd_b, _nd_f = bar_of({"verdict": "SAME_DAY",
                           "faces": {"card": "2026-11-13", "ticket": "2026-11-13",
                                     "page": "2026-11-13"}})
    leg("L7d a nested day is adopted only when every nested day agrees, and the path is named",
        _nd_b == "2026-11-13" and _nd_f == "faces.card")
    _nf_b, _nf_n = bar_of({"rows": [{"evidence_cutoff": "2026-11-13"},
                                    {"evidence_cutoff": "2026-11-12"}]})
    leg("L7e a section that names two days is not given either one",
        _nf_b is None and _nf_n is None)
    leg("L7f a schedule field is never read as the bar, even nested",
        bar_of({"a": {"decision_date": "2026-12-09", "k": 0.39}})[0] is None)
    leg("L7g a file path that happens to contain a date is not a date",
        bar_of({"artifact": "results/TICKET-2026-11-13.json"})[0] is None)
    _mix_doc = {"priced_bar": "2026-11-13",
                "good": {"faces": {"card": "2026-11-13", "page": "2026-11-13"}},
                "split": {"rows": [{"evidence_cutoff": "2026-11-13"},
                                   {"evidence_cutoff": "2026-11-12"}]}}
    _mb = section_bars(_mix_doc, legs=[])
    leg("L7h a self-disagreeing section is published as two days, not as 'no date'",
        _mb["by_key"] == {"good": "2026-11-13"}
        and list((_mb.get("undated_mixed") or {})) == ["split"]
        and (_mb["undated_mixed"]["split"].get("dates") or []) == ["2026-11-12", "2026-11-13"])

    # r1294: "off the headline" must mean OLDER. Once the repo and five-member lanes
    # reached 2026-11-13 while the book still priced 2026-11-12, four sections were listed
    # as lagging while they were the freshest numbers on the page.
    _ahead_doc = {"priced_bar": "2026-11-10", "a": {"evidence_cutoff": "2026-11-10"},
                  "old": {"evidence_cutoff": "2026-11-09"},
                  "new": {"evidence_cutoff": "2026-11-12"}}
    _ab = section_bars(_ahead_doc, legs=[])
    leg("L7c a section newer than the headline is counted as ahead, never as a lag",
        _ab["n_off_headline"] == 1 and _ab["n_ahead_of_headline"] == 1
        and [r["key"] for r in _ab["off_headline"]] == ["old"]
        and [r["key"] for r in _ab["ahead_of_headline"]] == ["new"])
    _am = [ln for ln in ticket_lines({"verdict": MIXED, "headline_bar": "2026-11-10",
                                      "n_sections": 2, "n_on_headline": 0,
                                      "n_off_headline": 1, "n_ahead_of_headline": 1,
                                      "sentence": "",
                                      "off_headline": [{"key": "old", "bar": "2026-11-09",
                                                        "lag_sessions": 1}],
                                      "ahead_of_headline": [{"key": "new", "bar": "2026-11-12",
                                                             "lag_sessions": 0}]})]
    leg("L7e the sheet's ahead table names the section and how far past the headline it is",
        any("| new | 2026-11-12 | 2 |" in ln for ln in _am)
        and         any("不能与页头上的数相加减" in ln for ln in _am))

    # r1316: the third state. Nothing behind the headline, one section ahead: the face used
    # to call that MIXED, a word every reader -- and the smoke leg that demands MIXED have a
    # lag behind it -- takes to mean someone IS behind. Its own sentence already named both
    # directions; only the word was lying.
    _ahp = os.path.join(ROOT, "results", "_tmp_section_bars_ahead.json")
    with open(_ahp, "w", encoding="utf-8") as fh:
        json.dump({"priced_bar": "2026-11-17", "a": {"evidence_cutoff": "2026-11-17"},
                   "new": {"evidence_cutoff": "2026-11-18"}}, fh)
    try:
        _ahf = assess(jsonp=_ahp, legs=[])
        leg("L7f nothing behind the headline but a section ahead gets its own verdict",
            _ahf["verdict"] == AHEAD and _ahf["n_off_headline"] == 0
            and _ahf["n_ahead_of_headline"] == 1 and "2026-11-18" in _ahf["sentence"]
            and "2026-11-17" in _ahf["sentence"])
    finally:
        try:
            os.remove(_ahp)
        except OSError:
            pass

    # r1653: the live page had 47 dated sections all on 2026-11-13 plus 9 sections with no
    # date at all, and the face called that PAGE_MIXES_BARS -- a word its own counts deny.
    # Both directions are pinned: one bar + an undated bucket is its own verdict, and a page
    # that really lags must still come back MIXED (the new branch must not swallow it).
    # The fixture must live on the repo's own volume: `assess` prints its page path with
    # os.path.relpath against ROOT, and a C: temp dir against a K: repo raises ValueError
    # (r1371/r1375 family, third copy -- the suite then never runs a single leg).
    _tmpbase = os.path.join(ROOT, ".codely-cli", "tmp")
    os.makedirs(_tmpbase, exist_ok=True)
    _tmpd = tempfile.mkdtemp(prefix="sb_r1653_", dir=_tmpbase)
    try:
        _tp = os.path.join(_tmpd, "page.json")
        with open(_tp, "w", encoding="utf-8") as _fh:
            json.dump({"priced_bar": "2026-11-10",
                       "a": {"evidence_cutoff": "2026-11-10"},
                       "b": {"panel_last_bar": "2026-11-10"},
                       "z": {"sentence": "no date anywhere"}}, _fh)
        _fu = assess(jsonp=_tp, cal=None, legs=[])
        leg("L7f a one-bar page with an undated bucket is not called MIXED",
            _fu["verdict"] == SINGLE_UNDATED and "无法核验" in _fu["sentence"])
        with open(_tp, "w", encoding="utf-8") as _fh:
            json.dump({"priced_bar": "2026-11-10",
                       "a": {"evidence_cutoff": "2026-11-10"},
                       "old": {"evidence_cutoff": "2026-11-06"}}, _fh)
        _fm = assess(jsonp=_tp, cal=None, legs=[])
        leg("L7g a page that really lags is still MIXED (the new branch did not swallow it)",
            _fm["verdict"] == MIXED and _fm["n_off_headline"] == 1)
    finally:
        shutil.rmtree(_tmpd, ignore_errors=True)

    leg("L8 a section ahead of the headline is not a lag",
        sessions_between("2026-11-10", "2026-11-06") == 0)
    leg("L9 the calendar counts sessions, not days",
        sessions_between("2026-11-06", "2026-11-10") == 2)
    leg("L10 the same date is zero sessions", sessions_between("2026-11-10", "2026-11-10") == 0)

    face = assess(jsonp=os.path.join(ROOT, "results", "_no_such_page.json"))
    leg("L11 a missing page says NO_PAGE and claims no bar",
        face["verdict"] == NO_PAGE and face["evidence_cutoff"] is None)

    t = "\n".join(ticket_lines(assess(jsonp=os.path.join(ROOT, "results", "_no_such_page.json"))))
    leg("L12 the sheet does not invent a bar for a page it cannot read", "没有页面" in t)

    # r1189 family: a stale section has two causes, and the second one is the only
    # actionable half. The face must say which, from a name match it states as a name match.
    guarded = {"priced_bar": "2026-11-10",
               "cost_tape": {"evidence_cutoff": "2026-10-30",
                             "artifact": "results/etf_book_cost_tape.json"},
               "lookahead": {"evidence_cutoff": "2026-10-30",
                             "artifact": "results/etf_book_lookahead_audit.json"}}
    LEGS_FAKE = ["etf_book_cost_tape", "etf_book_ceo_page", "etf_book_leg_attribution"]
    gsb = section_bars(guarded, legs=LEGS_FAKE)
    leg("L15 a section whose artifact name appears in a leg name is attributed to that leg",
        [r["guarded_by"] for r in gsb["off_headline"] if r["key"] == "cost_tape"] == [["etf_book_cost_tape"]])
    leg("L16 a stale section nothing in the chain names is printed as unguarded, by name",
        gsb["unguarded"] == ["lookahead"] and gsb["n_unguarded"] == 1)
    leg("L17 an unavailable leg list is 'not checked', never 'nothing guards it'",
        section_bars(guarded, legs=[])["n_unguarded"] is None
        and section_bars(guarded, legs=[])["unguarded"] is None)

    fx = guarded
    tmp = os.path.join(ROOT, "results", "_tmp_section_bars_fixture.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(fx, fh)
    try:
        f2 = assess(jsonp=tmp, legs=LEGS_FAKE)
        leg("L19 the printed sentence carries the split, not just the count of stale sections",
            "没有任何一条链腿重跑过" in f2["sentence"] and "lookahead" in f2["sentence"])
        leg("L20 the sheet's table marks the unguarded section in bold rather than leaving it blank",
            "**没有**" in "\n".join(ticket_lines(f2)))
        real = leg_names()
        leg("L21 every alias points at a leg that is actually in the chain",
            (not real) or all(l in real for ls in LEG_ALIASES.values() for l in ls))
        leg("L22 an aliased section is attributed to its real producer, not to nothing",
            (not real) or ("etf_book_leg_attribution" in
                           (section_bars({"priced_bar": "2026-11-10",
                                          "leg_split": {"evidence_cutoff": "2026-10-30",
                                                        "artifact": "results/etf_book_legs/latest.json"}},
                                         legs=real)["off_headline"][0]["guarded_by"] or [])))
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass

    # a real page on disk, when there is one: the face must agree with its own JSON
    md, js = _paths()
    if js and os.path.exists(js):
        with open(js, encoding="utf-8") as fh:
            real = json.load(fh)
        sbr = section_bars(real)
        leg("L13 on the page on disk every dated section is accounted for",
            sbr["n_sections"] + len(sbr["unknown_sections"]) ==
            sum(1 for k, v in real.items()
                if isinstance(v, dict) and k not in ("page_computed",)))
        leg("L14 the published verdict names the headline the page itself declares",
            sbr["headline_bar"] == headline_bar(real)[0])
    else:
        leg("L13 no page on disk: boundary stated, nothing claimed", True)
        leg("L14 no page on disk: boundary stated, nothing claimed", True)

    # ---- r1623: a page-computed section is not an unproduced one -----------------------
    pc_fx = {"priced_bar": "2026-11-12",
             "cash_yield": {"rate_date": "2026-11-11"},
             "cash_money": {"spot_date": "2026-11-11"},
             "lookahead": {"evidence_cutoff": "2026-10-30"},
             "page_computed": {"cash_yield": {"panel": "data/repo_daily/GC001.csv",
                                              "panel_last_bar": "2026-11-11",
                                              "owner_lane": "update_repo.py / bm-a"},
                               "cash_money": {"panel": "data/repo_daily/GC001.csv",
                                              "panel_last_bar": "2026-11-11",
                                              "owner_lane": "update_repo.py / bm-a"}}}
    psb = section_bars(pc_fx, legs=LEGS_FAKE)
    leg("L25 a section the page recomputes itself is not counted as having no producer",
        psb["page_computed"] == ["cash_money", "cash_yield"]
        and psb["no_writer"] == ["lookahead"]
        and "data/repo_daily/GC001.csv" in (psb["page_computed_panels"] or [""])[0])
    leg("L26 the provenance face is not itself a dated section",
        "page_computed" not in psb["unknown_sections"]
        and psb["n_sections"] + len(psb["unknown_sections"]) ==
        sum(1 for v in pc_fx.values() if isinstance(v, dict)) - 1)
    stale_pc = {"priced_bar": "2026-11-12", "cash_yield": {"rate_date": "2026-11-11"},
                "page_computed": {"cash_yield": {"panel": "p",
                                                 "panel_last_bar": "2026-11-12"}}}
    s2 = section_bars(stale_pc, legs=LEGS_FAKE)
    leg("L27 a page-computed section whose panel moved past it is a real debt",
        s2["page_computed"] == ["cash_yield"] and s2["page_computed_on_panel_tail"] == [])
    tmp2 = os.path.join(ROOT, "results", "_tmp_section_bars_pc.json")
    with open(tmp2, "w", encoding="utf-8") as fh:
        json.dump(pc_fx, fh)
    try:
        f3 = assess(jsonp=tmp2, legs=LEGS_FAKE)
        leg("L28 the sentence blames the panel that stopped, not a re-run nobody did",
            "不是没人重跑这节" in f3["sentence"] and "lookahead" in f3["sentence"])
        leg("L29 the sheet names the panel and its last bar for such a section",
            "页内重算（data/repo_daily/GC001.csv 末行 2026-11-11）" in "\n".join(ticket_lines(f3)))
    finally:
        try:
            os.unlink(tmp2)
        except OSError:
            pass

    # ---- r1627: "a leg mentions it" is not "a leg can move it" ---------------------------
    eng_fx = {"priced_bar": "2026-11-12",
              "cost_tape": {"evidence_cutoff": "2026-11-06",
                            "pricing": {"mode": "engine", "reprices_bar": False}},
              "dual": {"evidence_cutoff": "2026-11-05",
                       "artifact": "results/etf_book_leg_attribution.json"}}
    engb = section_bars(eng_fx, legs=LEGS_FAKE)
    leg("L30 a section priced by an engine behind a non-repricing leg is its own bucket",
        engb["engine_priced"] == ["cost_tape"] and engb["n_engine_priced"] == 1
        and [r["guarded_by"] for r in engb["off_headline"] if r["key"] == "cost_tape"]
        == [["etf_book_cost_tape"]])
    leg("L31 a guarded section that declares nothing is not counted as engine-priced",
        "dual" not in (engb["engine_priced"] or []))
    tmp3 = os.path.join(ROOT, "results", "_tmp_section_bars_engine.json")
    with open(tmp3, "w", encoding="utf-8") as fh:
        json.dump(eng_fx, fh)
    try:
        f4 = assess(jsonp=tmp3, legs=LEGS_FAKE)
        leg("L32 the sentence calls it data debt and does not say the page is blameless",
            "数据债" in f4["sentence"] and "cost_tape" in f4["sentence"]
            and "不是页面的错" not in f4["sentence"])
    finally:
        try:
            os.unlink(tmp3)
        except OSError:
            pass

    # ---- r1628: a window that ends here is not a bar that stopped here -------------------
    wb_fx = {"priced_bar": "2026-11-12",
             "sample_window": {"evidence_cutoff": "2026-10-26",
                               "window": ["2015-01-01", "2019-12-31"],
                               "page_window": ["2020-01-01", "2026-10-26"],
                               "artifact": "results/etf_book_spanning_pre2020.json"},
             "cost_tape": {"evidence_cutoff": "2026-10-30",
                           "artifact": "results/etf_book_cost_tape.json"}}
    wbb = section_bars(wb_fx, legs=LEGS_FAKE)
    leg("L33 a section whose own window ends on the date it states is window-bound, by name",
        wbb["window_bound"] == ["sample_window"] and wbb["n_window_bound"] == 1)
    leg("L34 the named worst lag is not the window-bound section (its lag cannot shrink by re-running a leg)",
        [r["key"] for r in wbb["off_headline"] if r["window_bound"]] == ["sample_window"])
    tmp4 = os.path.join(ROOT, "results", "_tmp_section_bars_window.json")
    with open(tmp4, "w", encoding="utf-8") as fh:
        json.dump(wb_fx, fh)
    try:
        f5 = assess(jsonp=tmp4, legs=LEGS_FAKE)
        leg("L35 the sentence names the window and does not call it the worst lag",
            "最差 cost_tape" in f5["sentence"] and "最差 sample_window" not in f5["sentence"]
            and "sample_window（2020-01-01 至 2026-10-26）" in f5["sentence"])
        leg("L36 the sheet prints the window, not a leg name, for that row",
            "窗口段（2020-01-01 至 2026-10-26）" in "\n".join(ticket_lines(f5)))
    finally:
        try:
            os.unlink(tmp4)
        except OSError:
            pass
    # form check, not name trust: a published window that does NOT end on the stated bar is
    # an ordinary lag and must stay one (the field name alone buys nothing).
    near = {"priced_bar": "2026-11-12",
            "x": {"evidence_cutoff": "2026-11-01", "window": ["2020-01-01", "2026-10-30"]}}
    leg("L37 a window ending somewhere else does not make its section window-bound",
        section_bars(near, legs=LEGS_FAKE)["n_window_bound"] == 0)

    # ---- r2386: "off the bar" has two opposite cures, and the sentence must not print one ---
    _OWN_LEGS = ["etf_book_width_fit", "etf_book_live_quote"]
    _mdir6 = os.path.join(ROOT, "results", "_tmp_machines_r2386")
    os.makedirs(_mdir6, exist_ok=True)
    _now6 = dt.datetime(2026, 12, 2, 16, 30, 0)

    def _hb6(machine, iso):
        with open(os.path.join(_mdir6, "%s.json" % machine), "w", encoding="utf-8") as fh:
            json.dump({"machine_id": machine, "last_seen": iso}, fh)
    try:
        _hb6("bm-a", "2026-11-18T04:20:00+08:00")   # 348.2 h quiet
        _hb6("bm-b", "2026-12-02T16:10:00+08:00")   # 20 min alive
        _c_fx = {"priced_bar": "2026-12-01",
                 "width_fit": {"evidence_cutoff": "2026-11-26",
                               "pricing": {"mode": "ticket_row", "reprices_bar": False,
                                           "on_bar": "2026-11-11"}},
                 "live_quote": {"evidence_cutoff": "2026-11-18"}}
        _cb = section_bars(_c_fx, legs=_OWN_LEGS, now=_now6, machine_dir=_mdir6)
        leg("L38b a section priced on the ticket's row is filed as design, not as a lag",
            _cb["n_priced_by_design"] == 1
            and _cb["priced_by_design"][0]["key"] == "width_fit"
            and _cb["priced_by_design"][0]["on_bar"] == "2026-11-11")
        leg("L38b2 the day a section's numbers were priced on wins over the panel bar it "
            "stands on (else a two-week-old table reads as today's)",
            _cb["by_key"].get("width_fit") == "2026-11-11"
            and [r["field"] for r in _cb["off_headline"] if r["key"] == "width_fit"]
            == ["pricing.on_bar"]
            and [r["lag_sessions"] for r in _cb["off_headline"]
                 if r["key"] == "width_fit"] == [14])
        leg("L38c a section whose writer stopped is filed by host, not folded into the design "
            "bucket",
            _cb["writer_quiet"] == [{"key": "live_quote", "leg": "etf_book_live_quote",
                                     "host": "bm-a", "bar": "2026-11-18"}]
            and _cb["n_writer_quiet"] == 1
            and [w["key"] for w in _cb["writers"]] == ["live_quote"])
        _tmp6 = os.path.join(ROOT, "results", "_tmp_section_bars_r2386.json")
        with open(_tmp6, "w", encoding="utf-8") as fh:
            json.dump(_c_fx, fh)
        try:
            _f6 = assess(jsonp=_tmp6, legs=_OWN_LEGS, now=_now6, machine_dir=_mdir6)
            _txt6 = _f6["sentence"]
            leg("L38d the sentence names the two causes separately and stops excusing both",
                "不是页面的错" not in _txt6
                and ("定价输入" in _txt6 or "按票面那一行定价" in _txt6))
            leg("L38e the stopped writer is named with its machine and how long it has been "
                "silent",
                "bm-a" in _txt6 and "写它" in _txt6 and "348.2 h" in _txt6)
            _sheet6 = "\n".join(ticket_lines(_f6))
            leg("L38f the sheet marks both rows instead of counting them as the same kind of lag",
                "按票面定价（不随 bar 走）" in _sheet6
                and "写者 bm-a 已停写" in _sheet6)
        finally:
            try:
                os.unlink(_tmp6)
            except OSError:
                pass
        # a repricing leg, or an engine, does not get the design exemption
        _rp = {"priced_bar": "2026-12-01",
               "a": {"evidence_cutoff": "2026-11-26",
                     "pricing": {"mode": "ticket_row", "reprices_bar": True}}}
        leg("L38g a section whose leg WOULD reprice the bar is not exempted by its mode",
            section_bars(_rp, legs=_OWN_LEGS)["n_priced_by_design"] == 0)
        _eg = {"priced_bar": "2026-12-01",
               "cost_tape": {"evidence_cutoff": "2026-11-06",
                             "pricing": {"mode": "engine", "reprices_bar": False}}}
        _egb = section_bars(_eg, legs=LEGS_FAKE)
        leg("L38h engine pricing stays data debt, never design",
            _egb["engine_priced"] == ["cost_tape"] and _egb["n_priced_by_design"] == 0)
        # same face, a host that is still beating: the bucket must empty (the check is about
        # the writer's liveness, not about the section being behind).
        _alive = {"priced_bar": "2026-12-01", "live_quote": {"evidence_cutoff": "2026-11-18"}}
        _saved_hosts = dict(LEG_WRITER_HOSTS)
        try:
            LEG_WRITER_HOSTS["etf_book_live_quote"] = "bm-b"
            _alb = section_bars(_alive, legs=["etf_book_live_quote"], now=_now6,
                                machine_dir=_mdir6)
            leg("L38i a live writer is not reported as stopped",
                _alb["n_writer_quiet"] == 0 and _alb["writers"][0]["state"] == "alive")
        finally:
            LEG_WRITER_HOSTS.clear()
            LEG_WRITER_HOSTS.update(_saved_hosts)
        # the map is a claim: check it against the producer's own guard text, and prove the
        # check can say no.
        leg("L38j every declared writer host is the host the producer script itself guards on",
            all(_guard_names_host(l, h) for l, h in LEG_WRITER_HOSTS.items()))
        leg("L38k that guard check can say no (a wrong host is caught, a missing script is None)",
            _guard_names_host("etf_book_live_quote", "bm-zz") is False
            and _guard_names_host("no_such_script_at_all", "bm-a") is None)
    finally:
        for _f in ("bm-a.json", "bm-b.json"):
            try:
                os.unlink(os.path.join(_mdir6, _f))
            except OSError:
                pass
        try:
            os.rmdir(_mdir6)
        except OSError:
            pass

    # ---- r1617: a section that says which day it prices is not "undatable" ---------------
    leg("L23 a date under another name is read, and a boolean that merely looks like one is not",
        bar_of({"rate_date": "2026-11-11"})[0] == "2026-11-11"
        and bar_of({"same_decision_bar": "True"})[0] is None
        and bar_of({"asof": "None", "repo_rate_date": "2026-11-11"})[0] == "2026-11-11")
    leg("L24 the next rebalance date is never read as the bar a section is priced on",
        bar_of({"decision_date": "2026-12-09", "k_order": 0.39})[0] is None)

    # ---- r1629: a stalled panel names its owner AND whether that owner is still there ----
    # Fixtures carry their own machine directory: the answer must not depend on which
    # machine happens to be in this checkout's shared tree (r1135 family).
    _mdir = os.path.join(ROOT, "results", "_tmp_machines_r1629")
    os.makedirs(_mdir, exist_ok=True)
    _now = dt.datetime(2026, 11, 13, 13, 0, 0)

    def _hb(machine, iso):
        with open(os.path.join(_mdir, "%s.json" % machine), "w", encoding="utf-8") as fh:
            json.dump({"machine_id": machine, "last_seen": iso}, fh)
    try:
        _hb("bm-a", "2026-11-12T20:30:00+08:00")   # 16.5 h quiet
        _hb("bm-b", "2026-11-13T12:40:00+08:00")   # 20 min alive
        _rows = [{"key": "cash_yield", "bar": "2026-11-11", "panel": "data/repo_daily/GC001.csv",
                  "panel_last_bar": "2026-11-11", "panel_last_write": "2026-11-12T08:58:35",
                  "owner_machine": "bm-a", "owner_runner": "update_repo.py"},
                 {"key": "cash_money", "bar": "2026-11-11", "panel": "data/repo_daily/GC001.csv",
                  "panel_last_bar": "2026-11-11", "panel_last_write": "2026-11-12T08:58:35",
                  "owner_machine": "bm-a", "owner_runner": "update_repo.py"}]
        _debt = panel_debt(_rows, now=_now, machine_dir=_mdir)
        leg("L38 one row per panel, naming the sections that hang off it",
            len(_debt) == 1 and _debt[0]["sections"] == ["cash_yield", "cash_money"])
        leg("L39 a panel whose owner stopped 16.5 h ago is a stopped lane, and says so",
            _debt[0]["owner_state"] == "quiet" and _debt[0]["owner_heartbeat_age_h"] == 16.5
            and "车道停了" in panel_debt_sentence(_debt)
            and _debt[0]["panel_write_age_h"] == 28.0)
        _debt2 = panel_debt([dict(_rows[0], owner_machine="bm-b")], now=_now,
                            machine_dir=_mdir)
        leg("L40 a live owner with a lagging panel reads 'the lane is alive, the panel has not "
            "moved' -- not a stopped machine",
            _debt2[0]["owner_state"] == "alive" and "车道活着" in panel_debt_sentence(_debt2))
        _debt3 = panel_debt([dict(_rows[0], owner_machine="bm-zz")], now=_now,
                           machine_dir=_mdir)
        leg("L41 a heartbeat that cannot be read is unknown, never dead",
            _debt3[0]["owner_state"] == "unknown" and _debt3[0]["owner_heartbeat_age_h"] is None
            and "未知不等于死机" in panel_debt_sentence(_debt3))
        leg("L42 a section that fell behind a panel which already moved is not upstream debt",
            panel_debt([{"key": "x", "bar": "2026-11-10", "panel": "p",
                         "panel_last_bar": "2026-11-11"}], now=_now, machine_dir=_mdir) == [])
    finally:
        for _f in ("bm-a.json", "bm-b.json"):
            try:
                os.unlink(os.path.join(_mdir, _f))
            except OSError:
                pass
        try:
            os.rmdir(_mdir)
        except OSError:
            pass

    # ---- r1656: the undated bucket is two opposite findings, not one ---------------------
    _split = {"priced_bar": "2026-11-13",
              "sources": {"ticket": "t.json", "no_bar_reason": "pointer_block"},
              "authority": {"owner_silent_h": 7.4, "no_bar_reason": "human_ages"},
              "owes": {"detail": "carries no priced pair"},
              "invented": {"detail": "x", "no_bar_reason": "because-i-said-so"}}
    _sb2 = section_bars(_split, legs=[])
    leg("L43 a section that declares it is not a measurement leaves the stamp-missing bucket",
        [x["key"] for x in _sb2["no_bar_by_design"]] == ["sources", "authority"]
        and _sb2["no_bar_by_design"][0]["reason"] == "pointer_block")
    leg("L44 an undated section that declares nothing still owes a date",
        _sb2["stamp_missing"] == ["owes", "invented"] and _sb2["n_stamp_missing"] == 2)
    leg("L45 an invented reason does not exempt a section -- only the enum does",
        "invented" in _sb2["stamp_missing"]
        and "invented" not in [x["key"] for x in _sb2["no_bar_by_design"]])
    leg("L46 the two buckets add up to the undated bucket (no section disappears in the split)",
        _sb2["n_no_bar_by_design"] + _sb2["n_stamp_missing"] == len(_sb2["unknown_sections"]))
    _txt = undated_split_sentence(_sb2)
    leg("L47 the sentence names the two causes and says which half can be chased",
        "按设计" in _txt and "欠一个日期" in _txt and "可以催" in _txt
        and undated_split_sentence({"no_bar_by_design": [], "stamp_missing": []}) == "")
    _s_none_owed = single_undated_sentence(dict(_sb2, stamp_missing=[], n_stamp_missing=0))
    _s_owed = single_undated_sentence({"headline_bar": "2026-11-13", "n_sections": 5,
                                       "unknown_sections": ["owes"], "no_bar_by_design": [],
                                       "stamp_missing": ["owes"]})
    leg("L48 when nothing owes a date the headline does not say 'cannot verify which day'",
        "无法核验" not in _s_none_owed and "按设计" in _s_none_owed
        and "无法核验" in _s_owed and "按设计" not in _s_owed)

    # r1533: `sum(1 for _, ok in legs)` counts every leg whatever its verdict -- a suite
    # that can print [FAIL] and still exit 0.
    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print(("[PASS] " if ok else "[FAIL] ") + name)
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def main(argv=None):
    # r1532's trap: a GBK console raising on a CJK glyph turns a green leg into a red one
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "selftest" or args.selftest:
        return selftest()
    if args.cmd == "check" or args.check:
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
