"""bm-c S6 chain runner (reusable).

Runs the 43 S6 data/panel maintenance legs in the order fixed by the round
prompt, records {leg, rc, elapsed} for each into
results/_r<round>bmc_s6_chain.json and prints a compact tail summary.

Usage: python Tools\\s6_chain_bmc.py <round_no>
       python Tools\\s6_chain_bmc.py --selftest      (14 offline legs, no chain run)
       python Tools\\s6_chain_bmc.py --only <names>  (touched legs only)
Bare ``python Tools\\s6_chain_bmc.py`` with NO argument is not a usage banner -- it
starts the whole chain (r1737: a session ran it looking for help, and the shell that
reaped the parent left one leg burning on disk). Ask for --selftest when you only
want to read the legs.
Exit 0 always (legs are recorded; non-zero legs are reported, not fatal) --
the round report must surface any rc!=0 leg verbatim.

Why a shared runner: the per-round chain used to be an ad-hoc script rebuilt
every window (r1179..r1182 clones) which cost most of the round's wall time in
generation rather than measurement.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime

# r1578: a leg's output must never be able to kill the chain that records it.
# The runner is normally started with stdout redirected to a file, where Python
# takes the ANSI code page (GBK on this host); one U+FFFD already in a leg's
# output then raised UnicodeEncodeError inside the summary print and the round
# lost the whole chain record (2026-11-12 11:16, leg `ladder_face` -- the run
# died with no results/_r<round>bmc_s6_chain.json at all). Replacing a character
# we cannot encode is always better than losing the evidence that the other
# legs ran.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass

LEGS = [
    ("dualrun", ["python", "scripts/pool_dualrun_reconcile.py", "run"]),
    # r1657: the audit's supply_floor flag had been red for 12.3 days and now
    # carries its cause -- but that cause lives in supply_candidates.json, a face
    # with no leg of its own and, until this round, written by hand only. Measured
    # on 2026-11-14: the audit was quoting a candidate face one generation old
    # (phase spread 9.04pp) while the receipt it derives from said 9.28pp, because
    # supply_calendar ran ~1,100 legs LATER in this same chain. Writer before the
    # reader (r1651 class, E569): both faces are built first, the audit that quotes
    # them second. Both read the PREVIOUS round's phase-gate receipt by design --
    # the receipt is itself a chain product, and quoting one generation is honest
    # as long as the audit and the faces read the same generation, which they now do.
    ("supply_calendar", ["python", "scripts/supply_calendar_face.py", "run"]),
    ("supply_candidates", ["python", "scripts/supply_candidate_face.py", "run"]),
    ("compute_audit", ["python", "scripts/compute_audit.py"]),
    # r1422: compute_audit has raised supply_floor (ready 0 < floor 3) for thirty
    # rounds and names fill_ladder as the remediation face -- but the ladder's own
    # report could not distinguish "22 of 23 catalog rows already burned" from "one
    # row is gated", because the id-idempotency skip drops spent rows silently. The
    # face below classifies every catalog row and joins the calendar verdict (r1421),
    # so the red carries both halves of its cause: nothing left to offer, and no
    # candidate passing its own calendar. Runs right after the audit that raises it.
    # r1921: `explain` classifies, but nothing on this chain ever RAN the ladder, so the
    # pool the floor is measured on drifted 35h behind the catalog while every explanation
    # re-derived itself. The writer is the bare call (0.2s, honest no-op when no lawful
    # candidate passes its own gates) and it goes first so `explain` describes a fresh pool.
    ("ladder_write", ["python", "Tools/fill_ladder.py"]),
    ("ladder_face", ["python", "Tools/fill_ladder.py", "explain"]),
    ("py_watermark", ["python", "scripts/py_watermark.py", "probe"]),
    ("update_daily", ["python", "scripts/update_daily.py"]),
    # The official exchange calendar, so "no new bar" stops being ambiguous: on
    # 2026-10-26 every panel leg printed no-op while the market had closed and the
    # feed had simply not published. The audit reads the sina trading-day list
    # (one request, then local for the rest of the year) and names the verdict.
    ("cal_audit", ["python", "scripts/exchange_calendar_audit.py", "run"]),
    # r1156: cal_audit gave ONE panel an independent reference and a verdict; every
    # other forward lane still judged "am I late?" from its own bytes, so a lane that
    # stops produces no error at all -- it just stops writing and its callers keep
    # reading yesterday's tail. Measured on 2026-10-30: popularity last wrote 10-20,
    # moneyflow 10-19 at a source block, repo 10-28, while every leg returned rc0.
    # The board re-judges every lane's declared tail against the same official
    # calendar (~0.2s, no network, no engine) and refuses to certify a tail whose
    # envelope does not name the machine that wrote it. It must run BEFORE
    # build_status (the dashboard renders it) -- r1290 class otherwise.
    # r1494: the sample below makes a claim about a 5,226-file panel, and the only
    # thing that can check it is the full scan -- which nothing in this table ever
    # ran. The result was a face read by two smoke legs and written by hand: on
    # any round after a panel advanced the page said "certification is older than
    # this scan" and both legs went red, which is how a gate turns into noise. The
    # scan now rides here behind a no-op gate (a panel whose bytes did not move is
    # carried forward with its own scan time), so an unchanged board costs <1s and
    # a bar landing costs one re-read. It runs BEFORE the board that quotes it:
    # the other order leaves the page printing yesterday's holder count against a
    # certification written seconds later, which is the mismatch the r1262 leg
    # exists to catch.
    ("data_lane_tail_certification",
     ["python", "scripts/data_lane_freshness.py", "certify"]),
    ("data_lane_freshness", ["python", "scripts/data_lane_freshness.py", "run"]),
    # r2498: every freshness face on this table judges a lane by ITS OWN envelope
    # ("my cutoff covers the expected bar"), so a source that refuses this machine
    # reads as "nothing to do". Measured 2026-12-06: moneyflow printed
    # `no-op: panel fresh` while its panel tail was 2026-11-20 against an official
    # 2026-12-04, and 38 of 40 lines in its refresh log were RemoteDisconnected.
    # Three faces are read from three different places on purpose -- panel bytes on
    # disk / the collector status envelope / the refresh log terminal verbs -- and
    # never merged into one number. SOURCE_DOWN is deliberately NOT spelled STALE:
    # paying the collector again cannot fix a source that closes every connection
    # (r1850 says only STALE earns a paid re-derive; r2475 family).
    ("lane_source_truth",
     ["python", "scripts/lane_source_truth.py", "--check",
      "--json", "results/lane_source_truth.json"]),
    # r2503: SOURCE_DOWN answers "the collector failed" but not "can this machine
    # reach the source at all", and those two need different repairs (patch a URL
    # vs change networks). Measured 2026-12-06: all six family x host cells refuse
    # this IP, while DIGEST-20260925 froze a PATH-level block (clist alive,
    # daykline dead) -- so the block escalated and no local retry pays. `--check`
    # re-derives the verdict from the stored matrix and prints STALE (rc3) once
    # that matrix is 12h old while the panel is behind, which is the only way a
    # refused source ever gets re-probed. Cheap leg: no network -- so the probe
    # itself rides the pair's writer half (chain_writer_audit: a script that can
    # run() with no writer on the chain is r1471 shape; it was red until this).
    ("moneyflow_egress_truth",
     ["python", "scripts/moneyflow_egress_truth.py", "--check"],
     ["python", "scripts/moneyflow_egress_truth.py", "run"]),
    # r2500: the forward ledger is published against an equal-weight basket and
    # nothing else, and in a RED tape that basket is the flattering rival. On
    # 2026-12-04 the book read -0.994% against -3.954% for the basket (+308bp),
    # while the SAME money left overnight on GC001 would have read +0.145%
    # (-114bp). Both are the same book; a reader shown only one of them has been
    # told half the arithmetic. This leg adds the cash arm, prints all three
    # yardsticks and the ledger's own noise band, and refuses to call any of it a
    # verdict. Both inputs are local, the refresh writes one face -- so STALE is
    # cheap to heal and this leg never asks a network for anything.
    ("etf_book_forward_vs_cash",
     ["python", "scripts/etf_book_forward_vs_cash.py", "--check"],
     ["python", "scripts/etf_book_forward_vs_cash.py"]),
    # r2691: the corridor asks one wallet question three ways (10M / 20M / 30M) through
    # the ladder's own builder. Its check fails when the 20M level stops repeating the
    # ladder's money cell; its refresh re-derives in ~10ms, so an upstream bar moving
    # forward heals here instead of leaving a red for a round.
    ("etf_book_capital_corridor",
     ["python", "scripts/etf_book_capital_corridor.py", "check"],
     ["python", "scripts/etf_book_capital_corridor.py", "run"]),
    # r2692: the corridor quotes one cell per wallet; this leg asks the obvious follow-up --
    # can the money be split across cells instead? It cannot: the cells share one name pool,
    # so the per-name 5% ADV budget does not add, and what actually grows capacity is another
    # book, not another parameter cell. Reads the corridor's two input faces, so an upstream
    # bar moving forward heals here in ~1s instead of leaving a red for a round.
    ("etf_book_split_capacity_alloc",
     ["python", "scripts/etf_book_split_capacity_alloc.py", "check"],
     ["python", "scripts/etf_book_split_capacity_alloc.py", "run"]),
    # r2693: r2692 argued split-from-caps; this leg asks the question that argument assumed --
    # do the 16 cells actually hold different names? Measured from the engine's own books:
    # no. Same-n cells are list-identical, small-n books are strict subsets of large-n books,
    # and every pair's joint capacity sits on the shared-budget line. It replays the panel
    # (about 100s on a full run), so its check is cheap and its refresh is a full re-derive;
    # an upstream bar moving forward heals here rather than leaving a red for a round.
    ("etf_book_cell_overlap_witness",
     ["python", "scripts/etf_book_cell_overlap_witness.py", "check"],
     ["python", "scripts/etf_book_cell_overlap_witness.py", "run"]),
    # r2694: every capacity face before this one measured the *history* (p90 rebalance);
    # this one measures today's five names at today's 40.2% risk weight, with the thin-day
    # (120d p10) ladder reading the verdict. Its check goes red if the live book's priced
    # bar moves without the face being re-derived.
    ("etf_book_today_capacity",
     ["python", "scripts/etf_book_today_capacity.py", "check"],
     ["python", "scripts/etf_book_today_capacity.py", "run"]),
    # r2695: r2694 quoted one quantile (p10) and left the other ten percent unsaid. This leg
    # recomputes the same question on all 120 sessions, counts the sessions the ticket would
    # breach 5% on, and prints the every-session ceiling. Its check requires the recomputed
    # p10 to still repeat the upstream face (drift = red) and the bar to be current (stale
    # = self-heal).
    # r2827: r2826 showed the ceiling had four mouths and one voice -- thin_day_census
    # computed it once and the other three faces imported or copied it. This leg is the
    # second voice: raw ticket + raw daily amounts, standard library only, no import of the
    # first ruler and no read of any results/etf_book_*.json, cross-checked by two traversals
    # (name-major vs day-major). It sits BEFORE the census because both price the same
    # inputs; the witness leg (which counts voices) runs after both.
    ("etf_book_ceiling_independent_ruler",
     ["python", "scripts/etf_book_ceiling_independent_ruler.py", "check"],
     ["python", "scripts/etf_book_ceiling_independent_ruler.py", "run"]),
    # r2829 (r2828's next-pointer): the ceiling got a second ruler in r2827, but `k_allow`
    # -- the weight the signature actually sizes the book by -- was still printed by one
    # face (the witness reported it SOLE). This leg is its second path and is shaped so the
    # two cannot share a bug: A builds the book-level ceiling first and scales it; B asks
    # each name its own k cap and takes the minimum, never building a ceiling at all. Same
    # inputs (raw live-book ticket + raw daily amounts, standard library only), no import of
    # the first face, no read of any results/etf_book_*.json. It sits next to the ceiling
    # ruler and BEFORE the witness, which counts voices after both have printed.
    ("etf_book_kallow_independent_ruler",
     ["python", "scripts/etf_book_kallow_independent_ruler.py", "check"],
     ["python", "scripts/etf_book_kallow_independent_ruler.py", "run"]),
    ("etf_book_thin_day_census",
     ["python", "scripts/etf_book_thin_day_census.py", "check"],
     ["python", "scripts/etf_book_thin_day_census.py", "run"]),
    # r2696: the census (r2695) lives on its own page; the trader opening ORDER-<bar>.md saw a
    # signed capital with no ceiling next to it. This leg reads the executable ticket (not the
    # live book) and prints signed capital vs the strict ceiling, plus the capital expansion
    # table (k_allow(X): at capital X the book weight must stay under k_allow). Its check
    # requires the recomputed ceiling to repeat the census on the same bar + weight (drift =
    # red; a different k is a different book, reported as WEIGHT_DIFFERS not a drift), and
    # self-heals on a stale bar.
    ("etf_book_order_capacity_gate",
     ["python", "scripts/etf_book_order_capacity_gate.py", "check"],
     ["python", "scripts/etf_book_order_capacity_gate.py", "run"]),
    # r2697: the expansion table answers "what fraction of the book", not "how many yuan".
    # r1797: the equity/bond sleeve split face quotes the 9% headline every downstream
    # reader (CEO page, order card) starts from, and it is the second copy of the same
    # leg chain -- so it carried the same one-day bulge unread. This leg re-prices all
    # four decision arms on both calibers; printed keys stay on the lag0 arm.
    # r2813 (r2766): this producer sat 3,300 lines AFTER its consumers (capital_confirmation,
    # capital_yield), so inside every single chain run the consumer judged yesterday's
    # equity face and printed INPUT_DRIFT; the repair rule only pays a rebuild on STALE, so
    # the red outlived every round. The producer now runs before the legs that read it.
    # Cost: ~309s, unchanged -- the same work just happens at the right position.
    ("etf_equity_alpha", ["python", "scripts/etf_equity_alpha.py", "run"]),
    # This gate is the pre-trade confirmation: signed capital vs the strict ceiling, the
    # invested-notional cap (ceiling x k_now) that no wallet size can exceed, the cash that
    # every yuan above the ceiling becomes, and the whole-lot executable grid at the weight
    # the capital allows. Its check requires the recomputed ceiling to repeat the capacity
    # gate on the same bar (drift = red) AND the signed-capital lot grid to reproduce the
    # ticket's own lots (LOT_DIFFERS = red -- one of the two faces is wrong about how much
    # stock the money buys); a moved bar is STALE (self-heal).
    ("etf_book_capital_confirmation",
     ["python", "scripts/etf_book_capital_confirmation.py", "check"],
     ["python", "scripts/etf_book_capital_confirmation.py", "run"]),
    # r2698: the confirmation gate prints the *fraction* (k must drop) and leaves the cash's
    # opportunity cost unverified. This face prices it: yield(X) = k_used(X)*equity_yield +
    # (1-k_used(X))*cash_yield, with equity from etf_equity_alpha's lag1 CAGR and cash from
    # the GC001 close. Its check requires every ladder rung and every finite target to
    # re-derive from the identity (drift = red) and holds input sha16 fingerprints (a moved
    # input is STALE = self-heal).
    ("etf_book_capital_yield",
     ["python", "scripts/etf_book_capital_yield.py", "check"],
     ["python", "scripts/etf_book_capital_yield.py", "run"]),
    # r2808: every face above prints one ceiling number and none of them said where it comes
    # from. This leg re-derives each per-name ceiling from the ticket + tape and prices the
    # leave-one-out move, so the reader learns the ceiling sits on a shelf (159758@2026-08-17)
    # rather than on a consensus. Its check re-derives the per-name floors and the LOO move
    # from the same bar (drift = red) and calls a moved priced bar STALE (self-heal).
    ("etf_book_ceiling_print_fragility",
     ["python", "scripts/etf_book_ceiling_print_fragility.py", "check"],
     ["python", "scripts/etf_book_ceiling_print_fragility.py", "run"]),
    # r2809: a ceiling that is a shelf also has a *date* -- the session the binding print
    # rolls out of the 120-day window. This leg rebuilds the flip ladder (sessions, not
    # dates) plus the tail-60/250 ruler sweep, so a moved panel or a published cutoff that
    # no longer matches the live bar goes STALE here instead of leaving a dated ladder on a
    # page nobody re-derives.
    ("etf_book_ceiling_flip_calendar",
     ["python", "scripts/etf_book_ceiling_flip_calendar.py", "check"],
     ["python", "scripts/etf_book_ceiling_flip_calendar.py", "run"]),
    # r2836 (r2833's next-pointer): r2811 asked whether the binding print is a recurring dry
    # name or a one-off, published the answer, and never put the face on the chain -- so when
    # the live book's priced bar advances the face keeps printing 2026-12-11 while every
    # other ceiling face moves (r2766 family: a published face with no leg cannot notice it
    # went stale). The leg runs `check --deep` (~6s) so both doors are closed: a moved priced
    # bar is STALE (the chain buys the rebuild) and the same bar with moved numbers is red.
    ("etf_book_ceiling_binding_quality",
     ["python", "scripts/etf_book_ceiling_binding_quality.py", "check", "--deep"],
     ["python", "scripts/etf_book_ceiling_binding_quality.py", "run"]),
    # r2699: the page has been printing two different books side by side -- the 12-name
    # ledger (34 forward bars, the only real track record) and a 5-name ticket it does not
    # own. This face converts the ledger's own `pending_fill` into lots (target sheet) and
    # into what actually has to trade (held book -> pending book), so the tracked book has
    # a sheet to follow. Its check requires the lot arithmetic to conserve capital and every
    # leg to stay inside its target (drift = red) and holds the ledger's sha16 (a moved
    # ledger is STALE = self-heal, never a false red).
    ("etf_book_forward_ticket",
     ["python", "scripts/etf_book_forward_ticket.py", "check"],
     ["python", "scripts/etf_book_forward_ticket.py", "run"]),
    # r2700: r2699 gave the tracked 12-name book a sheet; nobody then asked what capital that
    # sheet can carry. This leg answers it with the r2696 thin-day ruler imported (5% of the
    # thinnest traded value in 120 sessions), normalised into a ceiling, and quotes the desk
    # sheet's own published ceiling beside it as ANOTHER book (r1580: printed side by side,
    # never merged). Its check re-derives every per-name ceiling from the ticket + panel and
    # refuses a verdict that does not follow them; a moved ticket is STALE = self-heal.
    ("etf_book_forward_capacity",
     ["python", "scripts/etf_book_forward_capacity.py", "check"],
     ["python", "scripts/etf_book_forward_capacity.py", "run"]),
    # r2701: r2700 priced the ceiling and named ONE leg as the whole number. This leg asks the
    # question that follows -- if that leg were simply not in the pool, what would the book earn
    # and how much would it carry. Both arms run the card's own engine (next-open fill, 10bp/side,
    # 8% de-lever-only) and the same thin-day ruler, so neither is re-implemented. A leg that
    # never appears in a historical decision is reported as LEG_NEVER_PRICED_BY_HISTORY -- a
    # 0.00pp delta there is a measuring gap, not a bargain (r2603 family). Its check re-derives
    # both arms' ceilings from the tape and shouts STALE when the quoted card moves.
    ("etf_book_binding_leg_swap",
     ["python", "scripts/etf_book_binding_leg_swap.py", "check"],
     ["python", "scripts/etf_book_binding_leg_swap.py", "run"]),
    # r2702: r2701 priced ONE leg drop and the answer was empty -- the leg was held in 0 of 84
    # decisions, so the 0.00pp was a measuring gap, not a free swap. This leg walks the capacity
    # ladder upward: each rung blanks the previous rung's binding leg (the ruler picks it, never
    # the hand), re-runs the same engine on the cumulative blanked score, and reports the held
    # count in BOTH the baseline book and the rung before the drop -- so a leg that was never
    # held on the card but IS held in the counterfactual is not mistaken for free. It stops at
    # the capital target (20M) / rung cap / a ceiling that stalls. Its check re-derives every
    # rung's ceiling from the tape and refuses a dropped set that is not the previous binding
    # leg; a moved capacity card is STALE = self-heal, never a false red.
    ("etf_book_capacity_ladder",
     ["python", "scripts/etf_book_capacity_ladder.py", "check"],
     ["python", "scripts/etf_book_capacity_ladder.py", "run"]),
    # r2703: the capacity ladder priced dropping 159569 at -0.02pp, but 1/84 is a RATE whose
    # standard error is about its own size -- one held decision, one empty one, and the verdict
    # flips. This leg asks the forward question: does the paper ledger keep holding the dropped
    # legs? It reads the ladder's dropped set and the forward LEDGER twice -- bars[].panel_fp_names
    # is what the account actually holds, pending_fill.pending_names is what the last decision
    # WANTS (only a fill when fills_at_bar is set; r1290's exact defect is treating the two as one
    # record). Statistical unit is the DECISION CYCLE, not the bar (r2579: a cycle holds the book
    # for REBAL bars, so those bars are one draw). Today: 159569 is pending-only (1/84 has not
    # moved), while 562060 is held 20/34 bars but only 1 realised cycle -- too few to overturn the
    # historical rate. Re-derives every row from the two published faces; a moved face is STALE.
    ("etf_book_held_leg_forward_watch",
     ["python", "scripts/etf_book_held_leg_forward_watch.py", "check"],
     ["python", "scripts/etf_book_held_leg_forward_watch.py", "run"]),
    # r2735: r2726 wrote a preregistration card (rebal10_capacity_at_capital) and nothing
    # consumed it -- WORK-BANK stayed at 28 while the supply face kept printing W1 RED.
    # This leg buys the arm: rebal=10 vs rebal=20 on the same bond-free book at 20M/50M,
    # 5% of each name's 20-day median traded value, each arm paying its own measured tape
    # cost. Today: +2.85pp/yr at 20M but the paired 1,680-day difference is t=1.58 (p=0.115),
    # so ARM_UNDECIDABLE_AT_20M; at 50M the median fill needs 6.47 days and the lever brakes.
    ("etf_book_rebal10_capacity",
     ["python", "scripts/etf_book_rebal10_capacity.py", "--check"],
     ["python", "scripts/etf_book_rebal10_capacity.py"]),
    # r2704: two instruments point at the same 20M floor and were being quoted side by side.
    # The width path (r2686) reaches it only at N35/N40 and those cells REFUSE on Y4_top2_share,
    # deepening the only loss year as width grows. The leg-swap ladder (r2702) reaches it at
    # rung 6 -- but nobody had run the SAME frozen year gate on the rung books. This leg does:
    # it rebuilds the ladder's rungs (join_published proves they are the published books), keeps
    # each rung's equity series, and prints the gate word at that rung's OWN ceiling. Today:
    # rung 6 = 22,944,115 -> CONDITIONAL (only Y4_top2_share fails, and it already fails on the
    # base book at 75.8%), worst year flat at -1.75pp through all seven rungs -- swapping legs
    # buys capacity WITHOUT touching the year axis, which is the opposite of what adding width did.
    ("etf_book_ladder_year_axis",
     ["python", "scripts/etf_book_ladder_year_axis.py", "check"],
     ["python", "scripts/etf_book_ladder_year_axis.py", "run"]),
    # r2705: the ladder's "-0.02pp" is a flat-10bp reading; at the rung's own 9.42M ceiling
    # the book pays the square-root impact its size implies. This leg prices the one-off
    # ticket (names/weights/ADV/participation from book_in_force), replays the SAME book
    # through ImpactCost at k=5/10/20, and puts the rung ticket against the baseline ticket
    # on one ruler. A moved ladder or a prefix that no longer reproduces goes red on check.
    ("etf_book_ladder_ticket_impact",
     ["python", "scripts/etf_book_ladder_ticket_impact.py", "check"],
     ["python", "scripts/etf_book_ladder_ticket_impact.py", "run"]),
    # r2706: r2705 priced rung 3 (9.42M); this leg prices the ladder's LAST rung
    # (22,944,115) on the same arithmetic -- picks/scale from the published ladder,
    # the ceiling re-derived with ceilings_for (the 2-yuan gap is six-decimal scale
    # rounding), and the one-off rows/totals imported from r2705. It does NOT replay
    # the engine: the annual impact toll at 22.9M is the next gate, and the page says
    # so. A moved ladder or a moved rung-3 ticket goes red on check.
    ("etf_book_ladder_r6_entry_ticket",
     ["python", "scripts/etf_book_ladder_r6_entry_ticket.py", "check"],
     ["python", "scripts/etf_book_ladder_r6_entry_ticket.py", "run"]),
    # r2707: r2706 priced rung 6's ENTRY ticket; this leg prices HOLDING it -- the same
    # book replayed through ImpactCost at its OWN 22.9M ceiling (k=5/10/20), the annual
    # toll against the flat arm, its share of net, and the toll-to-entry ratio against
    # r2706's ticket. It does not rebuild the ladder: rung 6's dropped list is re-masked
    # and joined against the published picks/scale/ceiling/flat-cagr (all four must match).
    ("etf_book_ladder_r6_holding_toll",
     ["python", "scripts/etf_book_ladder_r6_holding_toll.py", "check"],
     ["python", "scripts/etf_book_ladder_r6_holding_toll.py", "run"]),
    # r2709: r2708 printed the width route's year-gate refusal (worst -15.46pp, top-2 79.5%)
    # but never priced the obvious repair. This leg blends the same N35_R20 book with the
    # GC001 cash leg across a weight grid and prints the four year checks, CAGR and the
    # 1/w-scaled capacity per weight, plus the Y4 headroom in pp. Verdict is imported from
    # candidate_year_gate; the reproduction gate joins both cells against the wide frontier.
    ("etf_book_width_gate_headroom",
     ["python", "scripts/etf_book_width_gate_headroom.py", "check"],
     ["python", "scripts/etf_book_width_gate_headroom.py", "run"]),
    # r2710: r2709 said "change where the return comes from". The coarsest executable
    # version is a per-ASSET-CLASS cap on the 35-name width book. This leg sweeps the cap
    # and reads the FROZEN year gate (never a friendlier one). Verdict: every rung still
    # fails Y4 (best 75.88%) while five of six turn Y3 green -- Y3 and Y4 are different
    # defects. Reproduction gate joins the base arm against the wide frontier.
    ("etf_book_class_cap_year_axis",
     ["python", "scripts/etf_book_class_cap_year_axis.py", "check"],
     ["python", "scripts/etf_book_class_cap_year_axis.py", "run"]),
    # r2711: r2710 showed the class cap cannot move Y4 and named an industry-level
    # neutralisation as the next (unbuilt) instrument. This leg builds it the cheapest
    # honest way: industry labels read off the ETF name table (longest keyword match),
    # broad/style and unmapped names each their own group, coverage printed. Same frozen
    # year gate. Verdict: no rung brings Y4 under 70% (best 76.25%), and the year-by-group
    # P&L shows 2025's +42.9% is spread across 科技/broad/commodity -- Y4 is a year
    # concentration, not an industry one, so cross-sectional caps cannot repair it.
    ("etf_book_industry_neutral_year_axis",
     ["python", "scripts/etf_book_industry_neutral_year_axis.py", "check"],
     ["python", "scripts/etf_book_industry_neutral_year_axis.py", "run"]),
    # r2712: r2711 closed with "Y4's numerator is which YEAR paid, not which industry paid".
    # This leg asks the layer above: does the same frozen gate read the BOOK or the MARKET?
    # Two benchmarks go through the identical execution chain (same eligibility, same 20-day
    # rebalance, same COST): a pool equal-weight (zero stock selection) and 510300 buy-and-hold.
    # The gate is then read on the absolute series AND on book-minus-benchmark excess. Verdict:
    # the gate reads the market's two years (pool_eq 168%, hs300 597%, both REFUSE; the book's
    # excess 65%/58% sit inside 70%), and the book's top-2 years (2020+2025) are exactly the
    # benchmarks' top-2 years.
    ("etf_book_year_gate_benchmark_ruler",
     ["python", "scripts/etf_book_year_gate_benchmark_ruler.py", "check"],
     ["python", "scripts/etf_book_year_gate_benchmark_ruler.py", "run"]),
    # r2713: r2712's benchmark ruler said the WIDTH book's Y4 is the market's two years. The
    # capacity ladder (r2702/r2704) reaches 20M with the same check failing -- is that ALSO the
    # market table? This leg puts the same two benchmarks on every rung's own series: the
    # target rung (22,944,115) reads book top-2 76.11% (2024+2025), excess vs pool_eq 95.21%
    # and vs 510300 71.9% -- both above 70% on all seven rungs. Verdict: the ladder's Y4
    # SURVIVES in excess (it is this book's own alpha, not the market's year table), the
    # opposite answer from the width book. A moved ladder (join fails) or a rung face that
    # no longer recomputes goes red here.
    ("etf_book_ladder_benchmark_ruler",
     ["python", "scripts/etf_book_ladder_benchmark_ruler.py", "check"],
     ["python", "scripts/etf_book_ladder_benchmark_ruler.py", "run"]),
    # r1249 (bm-a): D-20261104-05 asks @BigMoney, by 2026-11-06 12:00, to name ONE host per lane
    # with evidence, or the 2026-11-08 task re-enable stays refused (a double-run on the money
    # side is worse than a stopped lane). The answer already exists but in two places that
    # disagree -- config/lane_hosts.json (the 2026-10-21 redline) and the `owner` defaults inside
    # data_lane_freshness.LANES -- and only the audit's private precedence knows which wins. This
    # leg writes the winner down once, with its authority. Reads the freshness face, so it goes
    # after it; its own gate compares ownership only (liveness stays the freshness face's).
    ("lane_ownership_declaration", ["python", "scripts/lane_ownership_declaration.py", "run"]),
    # r1205: every freshness face on this line reads the INSTANT -- "is the
    # newest heartbeat/round younger than N minutes" -- so a round that writes
    # its heartbeat right after a four-hour stall reads green and the stall
    # leaves no trace (2026-11-01: the lane sat dead from 08:0x to 12:5x with
    # the loop tasks Disabled, and no face said so). This leg measures the gaps
    # between consecutive rounds, subtracts the machine's declared quiet
    # windows, and judges the gap that is still open.
    # --heal (r1217 bm-a): the leg must not merely say the lane is switched off.
    # On 2026-11-01 the saturation engine (the compute lane's ignition face) was
    # missing from LANE_TASKS entirely, so a dead engine read as LANE_ENABLED; and a
    # Disabled task costs the whole lane while a re-enable costs nothing. The leg now
    # flips Disabled tasks back on and records the readback in the same face.
    ("lane_silence", ["python", "scripts/lane_silence_audit.py", "--heal"]),
    ("market_regime", ["python", "scripts/market_regime.py"]),
    ("scorecard", ["python", "scripts/strategy_scorecard.py"]),
    ("market_clock", ["python", "scripts/market_clock_call.py", "run"]),
    # r2170: `data_lane_freshness` prints `taken_over=lhb<-bm-c` (owner bm-a silent
    # 206.9h >= TAKEOVER_STALE_MIN) and the panel sits one bar behind -- while this leg
    # printed `takeover refused: no --takeover flag` every round. Same shape as
    # update_heat / update_repo below and update_futures above: the permission was
    # granted, nobody exercised it. --takeover keeps the guard intact (a revived bm-a
    # whose heartbeat is fresher than the threshold keeps the lane and this call goes
    # back to a stdout-only no-op), and the stale-window / 30min throttle guards inside
    # the writer still decide whether anything is fetched at all.
    ("update_lhb", ["python", "scripts/update_lhb.py", "--takeover"]),
    # r2170: the institutional-seat aggregate of the same 龙虎榜 feed was DECLARED to this
    # machine (config/lane_hosts.json + the script's own lane guard) but had no driver in
    # any of the three sources the lag attribution reads -- no chain leg, no scheduled
    # task, no register script -- so the panel sat at 11-20 for four trading days while
    # every audit line said "owner bm-c, host alive". Declaration is not a driver. The
    # writer is the same no-op-when-covered shape as the rest of this family: one monthly
    # page, overlap check, append-only, ~21s when stale and zero network when the panel
    # already carries the expected complete bar day. It goes right after update_lhb
    # because it accumulates the same vendor's seat columns for the same 上榜 days.
    ("update_lhb_inst", ["python", "scripts/update_lhb_inst.py", "run"]),
    # r2171: the convertible-bond double-low book is the desk's SECOND return line, and it was
    # the last lane r2169 could only call `no_driver`: the writer (scripts/cb_dual_low.py) and
    # its panel were on disk, the panel stopped at 2026-11-20, and nothing in any of the four
    # sources the attribution reads ever asked it to run -- while results/cb_dual_low.json kept
    # printing that day's CAGR/SR as if it were today's. The writer now carries a gate of the
    # family's shape: `check` asks the official calendar for the expected complete bar day and
    # says STALE (naming both dates) when the face it published is behind, or when the built
    # panel's bytes moved without a reprice; `update` is the only thing that pays a fetch, and
    # it returns zero-network no-op the moment the panel covers that day. check is ~0.05s
    # (JSON + one stat); update is ~3-5min on a real bar (334 bonds incremental + rebuild +
    # 16 backtests) and is paid exactly once per stale window.
    ("update_cb_dual_low",
     ["python", "scripts/cb_dual_low.py", "check"],
     ["python", "scripts/cb_dual_low.py", "update"]),
    # r2650: the credit-proxy floor face rides behind the book it measures. Its check is a
    # bar-day comparison (r1934/r2475) so the chain pays nothing on a settled day; the
    # refresh re-prices 12 arms + 3 random baselines + 2 cost checks (~40s) once per window.
    ("cb_dual_low_credit_proxy_floor",
     ["python", "scripts/cb_dual_low_credit_proxy_floor.py", "check"],
     ["python", "scripts/cb_dual_low_credit_proxy_floor.py", "run"]),
    # r2797: the young sleeve (bond age < 60 sessions) went from capacity (r2793) to mix value
    # (r2794) to risk terms (r2795) to a ready-to-order sheet (r2796) in four rounds, and none of
    # the four faces was on any driver. A green face nobody re-derives is a face that drifts while
    # its card keeps printing (r1282/r2480), so all four get a leg here. Order matters: the ladder
    # prices the sleeve, mix reads the book against it, risk reads the ladder's arms, and the sheet
    # reads the ladder's ceiling -- so they sit in that order, right after the book they slice.
    # Every check is a bar-day comparison first (r1934/r2475): on a settled day the chain pays
    # 2-5s per leg and nothing is refetched; the refresh commands are the faces' own `run`.
    ("cb_dual_low_young_sleeve_ladder",
     ["python", "scripts/cb_dual_low_young_sleeve_ladder.py", "check"],
     ["python", "scripts/cb_dual_low_young_sleeve_ladder.py", "run"]),
    ("cb_dual_low_young_sleeve_mix",
     ["python", "scripts/cb_dual_low_young_sleeve_mix.py", "check"],
     ["python", "scripts/cb_dual_low_young_sleeve_mix.py", "run"]),
    ("cb_dual_low_young_sleeve_risk",
     ["python", "scripts/cb_dual_low_young_sleeve_risk.py", "check"],
     ["python", "scripts/cb_dual_low_young_sleeve_risk.py", "run"]),
    ("cb_dual_low_young_sleeve_sheet",
     ["python", "scripts/cb_dual_low_young_sleeve_sheet.py", "check"],
     ["python", "scripts/cb_dual_low_young_sleeve_sheet.py", "run"]),
    # r2172: the dual-low book could be followed, but nobody had printed whether the
    # twenty names it names can actually be held at a given capital -- one board lot is
    # `close*10` CNY, so the dearest name (lot 1,293) needs a 25,850 CNY book before it
    # gets any weight at 1/20, and the whole-lot grid only stops stranding more than 2%
    # at 518,625. The face imports the book's own screen (no rule drift) and prices the
    # grid on the last bar. check is a stat against the recorded panel stamp (~0.03s);
    # run re-prices on the same panel (~3s, zero network).
    ("cb_book_ticket_floor",
     ["python", "scripts/cb_book_ticket_floor.py", "--check"],
     ["python", "scripts/cb_book_ticket_floor.py"]),
    # r2173: two books, one wallet. Every face so far priced a book on its own; nobody had
    # asked whether splitting one wallet across both beats putting it all in the better
    # one. This face imports each parent's own backtest (no rule drift) and reads the two
    # daily equity series on their overlap. It is the most expensive check in this family
    # (~55s, because the ETF parent rebuilds its panel), so it sits behind a cheap stat:
    # check only compares the two recorded panel stamps and says STALE when either moved.
    ("book_pair_blend",
     ["python", "scripts/book_pair_blend.py", "check"],
     ["python", "scripts/book_pair_blend.py", "run"]),
    # r2175: the year table sits on the blend face and depends on two of its numbers (the
    # sleeve weight and the window end), not on its bytes -- so its own check stays cheap
    # even though the blend face above is rebuilt every time it goes stale.
    ("book_pair_years",
     ["python", "scripts/book_pair_years.py", "check"],
     ["python", "scripts/book_pair_years.py", "run"]),
    # r2176: the blend face priced the split and its own caliber line admitted the move
    # between the two books was not modelled ("a reader who moves money between them pays
    # it"). This leg prices exactly that move on six cadences. Its check reads the two
    # parent panel stamps plus the blend page's TARGET NUMBER -- not that page's bytes, so
    # a republish with the same weight does not cost a 60s rebuild (r1935).
    ("book_pair_rebalance",
     ["python", "scripts/book_pair_rebalance.py", "check"],
     ["python", "scripts/book_pair_rebalance.py", "run"]),
    # r2179: every face in this family that prints 30/70 inherits the same admission -- it
    # is the weight that maximised Sharpe on the whole overlap, i.e. a weight found by
    # looking at the answer. This leg asks the only question left: what would a reader who
    # only knew the past have held, and what would that rule have paid? It picks the weight
    # from trailing Sharpe at each decision and charges the same 2x10bp move. check is two
    # panel stats plus the blend page's target number (~0.13s); run walks six arms (~66s).
    ("book_pair_weight_rule",
     ["python", "scripts/book_pair_weight_rule.py", "check"],
     ["python", "scripts/book_pair_weight_rule.py", "run"]),
    # r2181: r2179 asked whether the split can carry the ETF's bad year and got a partial
    # answer (78 losing rolling years, better in exactly half of the 32 losing months). It
    # stayed an orphan face -- published, read by nobody -- until this leg. Its check leans
    # on the parent's sleeve weight and window end plus the cb panel stamp (~0.15s); the
    # run walks 1,419 rolling windows plus the month table (~13s).
    ("book_pair_worst_windows",
     ["python", "scripts/book_pair_worst_windows.py", "check"],
     ["python", "scripts/book_pair_worst_windows.py", "run"]),
    # r2184: two faces in this family were published and never given a driver (r1282
    # orphan class): split_ci (r2180) puts a confidence interval under the cushion, and
    # cushion_regime (r2183) is the premium-regime rule that decides whether the cb
    # sleeve is held this month -- its `current.today` block is what the reader's page
    # quotes for "today the sleeve sits in cash".  Both checks name an external anchor
    # (the blend page's weight/window, and the cb panel stamp), so the walk is only paid
    # when a parent moved.  Writer order: both read the blend face rebuilt above.
    ("book_pair_split_ci",
     ["python", "scripts/book_pair_split_ci.py", "check"],
     ["python", "scripts/book_pair_split_ci.py", "run"]),
    ("book_pair_cushion_regime",
     ["python", "scripts/book_pair_cushion_regime.py", "check"],
     ["python", "scripts/book_pair_cushion_regime.py", "run"]),
    # r2185: cushion_regime prices the cash rule on the whole CB market's median premium,
    # and that label now drives a live decision.  This face prices the same rule on the
    # premium of the 20 bonds the sleeve actually holds (expanding and trailing windows)
    # and prints today's reading on each -- the second ruler has to be rebuilt with the
    # parents it reads, not left as a snapshot of the day it was written.
    ("book_pair_sleeve_premium",
     ["python", "scripts/book_pair_sleeve_premium.py", "check"],
     ["python", "scripts/book_pair_sleeve_premium.py", "run"]),
    # r2217: the CEO page's ⑩b prints the sleeve's reading next to its own rich line, and
    # that reads like an answer -- but the reading is a median of whichever 20 bonds the
    # rule holds, and a re-pick moves about half of them the same day.  This face prices
    # that step against an ordinary day's move and against today's distance to the nearest
    # tertile edge.  It must land AFTER its parent (it reconciles to it at 1e-9) and
    # BEFORE ceo_live_usage (r1318 producer-before-consumer); ~20s, no network.
    ("book_pair_sleeve_turnover",
     ["python", "scripts/book_pair_sleeve_turnover.py", "check"],
     ["python", "scripts/book_pair_sleeve_turnover.py", "build"]),
    ("update_zt_pool", ["python", "scripts/update_zt_pool.py"]),
    ("update_heat", ["python", "scripts/update_heat.py", "--takeover"]),
    # r1850: this lane is bm-a's (R31), and bm-a's heartbeat had been silent 25.6h --
    # so on this machine the leg printed its honest no-op every round while the
    # main-continuous panel fell to 11-18 (IC/TF 11-17) and the whole carry book priced
    # a day the market had already moved past. The standing --takeover consent r1276
    # established is the same shape the two bm-b panels carry below: the flag is only
    # half the gate, update_futures still refuses unless the owner heartbeat is stale
    # by >= TAKEOVER_STALE_MIN, so a live bm-a keeps ownership.
    ("update_futures", ["python", "scripts/update_futures.py", "--takeover"]),
    # r1689: the basis face was measured by hand on 11-14 (idx_fut_basis.json) and its
    # timing test was written the night after -- and neither had a leg, so the two faces
    # a reader could open were frozen at the hour someone typed them. Writer before
    # reader, same as the rest of this table: the face prices the premium, the timing
    # face asks whether the discount's width carries the next 20 days and prints the
    # ratio that decides whether that is a forecast or merely the discount closing.
    # Both read the futures panel refreshed immediately above; ~4s, no network, no judge.
    ("idx_fut_basis", ["python", "scripts/idx_fut_basis.py"]),
    ("idx_fut_basis_timing", ["python", "scripts/idx_fut_basis_timing.py"]),
    # r1690: the timing face says the width carries the next 20 days and that the carry
    # IS the discount closing -- it never says whether waiting for that width is worth
    # the drift given up while sitting in repo. This leg prices the three arms (always
    # in / wide-only / always cash) on identical capital and one volatility leash, and
    # asserts A-B equals the skipped in-market return plus the cost difference, so the
    # decomposition cannot drift into a story. Reads the same futures panel and the
    # repo panel; ~2s, no network, no judge, selects nothing.
    ("idx_fut_basis_wait", ["python", "scripts/idx_fut_basis_wait.py"]),
    # r1693: r1691 closed the T-TF curve line on a face that no leg ever wrote -- the
    # verdict was priced once by hand and the chain had no producer for it, so the KILL
    # a reader finds in results/treasury_curve_spread.json could only age. Both legs ride
    # behind the futures panel: the spread face prices the mechanism, the mask audit asks
    # whether its roll mask (a size rule, on an instrument whose contract switch is the
    # size of an ordinary day) is what produced the answer, by re-running the imported
    # mechanism under four masks and publishing the envelope. ~10s + ~4s, no network.
    ("treasury_curve_spread", ["python", "scripts/treasury_curve_spread.py"]),
    ("treasury_curve_mask_audit", ["python", "scripts/treasury_curve_mask_audit.py"]),
    # r2090: r1860 taught that the page a reader opens is only fixed for ONE generation --
    # its readings now live in a marker block re-rendered from results/treasury_curve_verdict.json,
    # but no leg ever paid for that re-render, so every bar the spread face advances leaves
    # research/TREASURY_CURVE_VERDICT.md quoting yesterday (measured 2026-11-25: page cutoff
    # 2026-11-23 / 2389 bars vs face 2026-11-24 / 2390 bars; smoke leg red rc3 CHECK_STALE).
    # check=--check says STALE in its own words (r1850: the contract word, not a description),
    # run=--write costs ~0.1s and touches only the block between its markers. No network.
    ("treasury_curve_page", ["python", "scripts/treasury_curve_page.py", "--check"],
     ["python", "scripts/treasury_curve_page.py", "--write"]),
    # r2090: "which of the red legs are real" was answered by hand for three rounds and
    # neither face ever got a producer -- the r1282 orphan shape, where a photograph of
    # one smoke roster drifts silently while rounds keep landing. Both legs key their
    # identity on the roster's own `ts` (logs/smoke_legs.json), so they cost nothing on a
    # round that did not run the suite and pay exactly once when it did. triage is ~2s and
    # re-buckets the roster; recheck re-asks each red leg's own check entry (~35s for 18
    # legs) and says STALE in its own words -- the word the chain reads (r1850).
    ("smoke_red_triage", ["python", "scripts/smoke_red_triage.py"]),
    ("smoke_red_recheck",
     ["python", "scripts/smoke_red_recheck.py", "--check"],
     ["python", "scripts/smoke_red_recheck.py", "--triage",
      "results/smoke_red_triage.json"]),
    # r1693 (adopted from the killed r1692 body): the index-futures splice audit was written
    # on 11-14/15 and left untracked with no leg -- the same "no producer" shape. It reads
    # the IF/IC/IH/IM panel refreshed above and re-derives the carry under a calendar-anchored
    # roll mask (quarterly, third Friday) instead of a size rule. ~1s, no network, no judge.
    ("idx_fut_roll_gap", ["python", "scripts/idx_fut_roll_gap.py"]),
    # r1696: every carry number above is priced with a roll mask, and both masks in use were
    # guesses. This leg replaces the guess with the observation -- it names the contract the
    # published continuous is quoting each day by matching its close to a contract close to
    # the tick, so a masked day is exactly a day the series changed contract. Cache-first;
    # at most 6 new contract codes per round, newest month first, so it heals the live end of
    # the series without holding the chain for the ~400-code first pull. ~1-15s, no judge.
    ("idx_fut_contract_roll", ["python", "scripts/idx_fut_contract_roll.py",
                               "--max-pull=6", "--write-doc"]),
    # r1697: every carry number above is a daily difference with the seam deleted -- a model
    # of rolling, not a roll. This leg books the roll instead: hold the contract with the
    # most open interest, move when another takes that over by 5%, mark both legs at the same
    # close, and charge a cost ladder on the switches. It reads the contract cache the leg
    # above fills (no network), so a masked day cannot flatter a number here. ~1-3s.
    ("idx_fut_real_nav", ["python", "scripts/idx_fut_real_nav.py", "--write-doc"]),
    # r1698: the roll book above prices every switch at the same close, which leaves exactly
    # one cost still assumed -- crossing the spread twice, published as fee + one tick each
    # leg. This leg prices it from each contract's own high/low (Corwin-Schultz, imported
    # from the ETF cost tape, not re-derived), splits the rolls by the day's range to show
    # the estimator saturating on futures, and then states the thing that matters: which
    # lines' break-evens sit inside the band the tape cannot resolve. Reads the same cache;
    # ~2-4s, no network, no judge.
    ("idx_fut_roll_cost", ["python", "scripts/idx_fut_roll_cost.py", "--write-doc"]),
    # r1931: the two faces above answer "how thick is the discount" and "what does one roll
    # cost", but not the choice made when a position is sized: hold the front and roll
    # monthly, or hold the quarter contract and roll four times a year. This leg runs both
    # policies over the same calendar on the contract panel (carry = daily futures-minus-index
    # excess, roll-day splices excluded, an entry needs volume>0), prices them at the
    # roll-cost face's three bands, and states per product which one wins and by how many CNY
    # a lot a year. Reads the roll-cost face above, so it must sit after it; ~3-5s, no
    # network, no judge.
    ("idx_fut_roll_tenor",
     ["python", "scripts/idx_fut_roll_tenor.py", "--check"],
     ["python", "scripts/idx_fut_roll_tenor.py", "--write-doc"]),
    # r1699: the roll book was published in rupees of carry per year and the desk's own book
    # in risk units, so the only question that allocates money ("the next yuan: the ETF book
    # or the carry sleeve?") had no face. This leg adds the missing half -- vol, Sharpe,
    # drawdown, underwater run, the same series scaled to the desk's 8% target, the margin
    # identity (capital = margin + |drawdown|), the blend grid against the adopted book, and
    # the form this desk can actually hold (owning the future instead of the ETF, since the
    # spread needs a short leg nobody here can borrow). Rides behind the roll book it reads;
    # ~50s, no network.
    ("idx_fut_carry_risk", ["python", "scripts/idx_fut_carry_risk.py", "run",
                            "--write-doc"]),
    # r1695: the carry-per-capital face had a `checkdoc` guard and no producer -- the same
    # "produced once by hand, then read" class (r1282/r1471). It now prices the same gates
    # under two roll masks and that column flips IC/IM over the 3% line, so letting it age
    # is no longer cosmetic: a stale face would keep publishing the old admission list
    # beside a page that names the flip. Rides behind the roll-gap leg it reads. ~1s.
    ("idx_fut_carry_capital", ["python", "scripts/idx_fut_carry_capital.py",
                               "run", "--write-doc"]),
    # r1714: the desk sheet says IH is the only future a 1M account can post margin for and
    # the least rewarding of the four; the other half of that sentence -- "then hedge the
    # book's index leg with it" -- had no face. This one prices the hedge and the coarse
    # unit together: beta 0.0745 (2.0% of the book's variance), a correctly sized short
    # makes the Sharpe worse, and one lot is 11x the short beta asks for at 1M. Reads the
    # book's NAV series and the named switch days; ~2s, no network, buys nothing.
    ("etf_book_ih_hedge", ["python", "scripts/etf_book_ih_hedge.py", "run"]),
    # r1715: the hedge above turns on a beta measured on 52 crash days. The interval is its
    # own face -- 2000 circular 21-bar-block resamples: the tail beta survives (0.613,
    # [0.110, 0.833], above the average in 96% of draws) while the Sharpe change from a
    # correctly sized short does not [-0.099, +0.071]. Reads the same series and the same
    # switch-day rule through etf_book_ih_hedge (imported), ~30s, no network, buys nothing.
    ("etf_book_ih_tail_ci", ["python", "scripts/etf_book_ih_tail_ci.py", "run"]),
    # r1721: the IH study ended on a unit problem, and only IH ever got that treatment.
    # This leg asks it of every instrument the desk can put on: one lot's notional as a
    # share of the account against a 30% line -- at 1M all four index futures are "the
    # whole book" (IC 127.5%, IM 125.5%, IF 118.7%, IH 82.0%) while every ETF lot is a
    # rounding error (<=0.1%); six commodity/bond futures carry no declared multiplier in
    # this repo and are listed as such rather than guessed. ~1s, no network, sizes nothing.
    ("etf_book_lot_floor", ["python", "scripts/etf_book_lot_floor.py", "run"]),
    # r2405: the seat-count face had no leg of its own, so when its control stopped
    # reproducing (0.28pp of engine drift since r1759, proven by
    # scripts/panel_restatement_probe.py to be code and not data) the only reader was one
    # smoke leg. check is ~1s and says STALE in its own words when the engine generation
    # under it moves; run re-prices and costs ~90s.
    ("etf_book_seat_mde", ["python", "scripts/etf_book_seat_mde.py", "--check"],
     ["python", "scripts/etf_book_seat_mde.py", "run"]),
    # r1725: r1724 fixed one lane by hand -- futures carried a TS.csv its own roster
    # (VARIETIES) never named, so the gate kept answering "covered" over a member that
    # was 50 sessions dead. This leg asks the same question of every lane that owns a
    # closed panel directory: a file on disk the roster does not name is refreshed by
    # nobody (002731/301139 in astock_daily today), a roster member with no file is a
    # promise with no panel (five codes), and a deliberately frozen archive
    # (minute_feed's five v1.0/v1.1 codes) is printed rather than counted as a defect.
    # An unreadable roster is its own verdict, never green. ~1s, no network, sizes nothing.
    ("lane_roster_disk_audit", ["python", "scripts/lane_roster_disk_audit.py", "run"]),
    # r1729: the roster audit found ONE lane publishing its universe as a number
    # (options: panel.universe=254). This leg asks every lane receipt the same
    # question and then the one the first answer cannot settle: could anyone
    # re-check that count by name? futures lists its 10 varieties in the receipt;
    # options' 254 is only countable against a tracked panel; moneyflow's 5226
    # matches this machine's gitignored copy (one host's number, r1290); sina_mf
    # claims 5227 with no panel here at all; repo names the 2 terms it fetched
    # while quoting 11. Bucketed panels refuse the comparison instead of going red.
    # ~1s, no network, reads receipts and file names only.
    ("count_only_claims", ["python", "scripts/count_only_claims.py", "run"]),
    # r1735: three event families (LHB bought/sold, 涨停池 follow) had their verdicts
    # published on a close-to-close number that no book can buy. This leg is the face's
    # producer: it re-derives the page from the JSON every round (so the page can never be
    # hand-edited between rounds) and rebuilds the panels only when the price panel's last
    # bar moved past what the face already read -- ~0.2s in steady state, ~130s on a new
    # bar. Rebuilding every round would re-date a measurement nobody re-read.
    ("event_exec_gate", ["python", "scripts/event_exec_gate.py", "refresh"]),
    # r1737: ``event_exec_gate audit`` (r1736) walked 3,830 published faces and named every
    # one that says ADMIT without ever showing a buyable entry -- and got 252 of them wrong,
    # all of them freeze-window seat gates whose ADMIT means "this band may be seated, the
    # seat is vacant". The audit now reads that meaning off the protocol shape (seat ledger +
    # origin occupancy + band ranges) instead of the file name; this leg is what keeps the
    # answer from ageing: a face published next week that admits a position unpriced is named
    # the round it lands. ~3s, no network, reads results/*.json only.
    ("event_exec_gate_audit", ["python", "scripts/event_exec_gate.py", "audit"]),
    # r1864: the DIVLOWVOL sleeve publishes a 20-name list and stops -- no face ever asked
    # what that published list earned, so the CEO page's "欠 1 次调仓" was a bare count with
    # no money in it. The producer enters on the first bar strictly after the list's own
    # as_of (a close you only knew afterwards is not a fill), carries an unbuyable name as
    # cash, measures a name that stops printing to its own last bar, and benchmarks against
    # equal weight of every symbol with bars on both ends of the same window. The check leg
    # re-derives the page from the panel; only the benchmark membership can move while the
    # A-share collector is still writing, and when it does the line says BENCH_PANEL_MOVED
    # rather than passing quietly. ~3s + ~3s, no network, no judge, selects nothing.
    ("divlowvol_live_track", ["python", "scripts/divlowvol_live_track.py", "run"]),
    ("divlowvol_live_track_check", ["python", "scripts/divlowvol_live_track.py", "check"]),
    # r1730: two published faces described the same carry position and never met. The desk
    # sheet's ladder sizes by the margin box and prints 1,000,000 CNY holding 3 IC lots at
    # 67%/yr; the capital face sizes by vol target and refuses at every tier. Both are
    # arithmetically right and the reader has to pick one. This leg replays the desk
    # sheet's own size through history against the maintenance-margin line: IC is
    # force-liquidated 2018-07-05/08-06 and IM between 2023-10-19 and 2024-01-22, at all
    # four tiers from 1M to 10M, so the ladder is a return on a position nobody can hold.
    # ~1s, no network; assumptions are printed in the face and the verdict is re-derived
    # from its own ladder.
    ("idx_fut_leverage_washout", ["python", "scripts/idx_fut_leverage_washout.py", "run"]),
    # r1716: the book's own engine prices its idle sleeve at 0 (the vol target de-levers
    # into cash) while etf_book_cash_vehicle already priced that same cash at 1.77%/yr and
    # the newest ticket already carries it -- two published faces for one sleeve, never
    # composed (E240). This leg publishes the composition on the engine's own step returns,
    # so the zero-cash control is exact (max rel err 1.9e-15) and the cash-vehicle rate is
    # reproduced on its own published window (gap 0.4bp). ~38s, no network, no judge; the
    # gate is frozen in the script and the verdict is re-derived off its own readings.
    ("etf_book_idle_cash", ["python", "scripts/etf_book_idle_cash.py"]),
    # r1721: the cash section prints one gap (-50.81bp) for two causes, and calls the two
    # calibers "the same" within 1bp -- a band nobody had measured. This leg measures it on
    # the published window: only 1.26% of 1662 bars land inside 1bp (median 33.5bp), and the
    # gap splits into +24.65bp commission and -75.45bp rate, so nearly half of "the market
    # pays less" is the vehicle's own fee. ~3s, no network, changes no ticket.
    ("etf_book_cash_caliber_band", ["python", "scripts/etf_book_cash_caliber_band.py"]),
    # r1791: idx_fut_basis.load_index returns the on-disk cache the moment the file
    # exists, so data/index_daily could only move when a human ran download_indexes.py.
    # Nobody did -- on 2026-11-17 the four files ended 2026-11-13 while the futures panel
    # had bars through 11-16, and r1777 recorded the carry book's discount legs as "a
    # no-producer face, not a data-source failure". This is the producer: append-only,
    # overlap-checked (a re-based vendor row is refused, not swallowed), 15:30
    # completeness gate, zero-network no-op when current, bm-c lane (R31). It changes no
    # reader -- it stops the cache from freezing. ~30s when stale, instant no-op after.
    ("update_index_daily", ["python", "scripts/update_index_daily.py"]),
    # r2822: the r2821 smoke left idx_fut_proxy_noise UNVERIFIED for the second round
    # running (r2736 the first) -- its reading (can the ETF close stand in for the basis?)
    # is priced off the futures/index/ETF panels, and no leg owned the re-derive, so every
    # bar the panels add left it a generation behind until a session remembered (r1322 on
    # a face whose own verdict is about substituting one ruler for another). Check
    # re-derives both arms and says STALE in the chain's word (rc2) when they moved; the
    # writer is the bare call (~0.6s, local only) and sits right where its three input
    # panels were refreshed above.
    ("idx_fut_proxy_noise",
     ["python", "scripts/idx_fut_proxy_noise.py", "--check"],
     ["python", "scripts/idx_fut_proxy_noise.py"]),
    # r1701: the carry family had a judgement but nothing a desk could act on -- no contract
    # name, no lot count, no margin, no next-roll answer, and the IM/IH gap was refused
    # without saying why. This leg publishes the morning sheet off the panels the legs above
    # refresh, reads the judgement rather than recomputing it, and carries the refusal
    # reason instead of a dash. ~3s, no network, adopts nothing.
    ("idx_fut_desk_sheet", ["python", "scripts/idx_fut_desk_sheet.py", "--write-doc"]),
    # r1776: the desk sheet names a position but nothing booked it forward, so DIRECTION
    # 20261114 sec.5's "the NAV this book has accumulated from today" had no home -- every
    # carry face on disk is a replay, and a month from now the honest answer would still be
    # a backtest. This leg marks the published ticket (contract, recommended lots,
    # multiplier) to the contract closes, one line a day, never rewriting a line it already
    # has. It reads the sheet, it does not re-judge it; the index leg rides beside the
    # futures leg so the ticket's excess carry is separable from the index's own move.
    # ~4s, no network (cached panels), adopts nothing.
    ("idx_fut_carry_paper", ["python", "scripts/idx_fut_carry_paper.py", "run"]),
    # r1845: the paper book is append-only, so a mark it has published stays published
    # even when the panel behind it no longer holds the row (live: IC2612/IM2612 carry a
    # 2026-11-17 bar whose close is the main-continuous close, while the contract panel's
    # last write was 2026-11-16 22:30). This leg asks the question the book cannot ask
    # itself -- is every published bar still on the contract panel, and if not, is the
    # number the other panel's close or a number no panel produces. Reads the ledger and
    # both panels; writes only its own two files. ~1s, no network, no judge.
    # r1847: the contract panel that question reads had no producer in the repo at all, so
    # it froze at 11-16 while the book priced 11-18. This leg is that producer: the eight
    # still-trading contracts refreshed from the same sina daily endpoint the continuous
    # panel uses, append-only with row overlap validation, ~25s, 2.5s per request. It must
    # run BEFORE futures_book_marks, or the reader audits yesterday's panel.
    ("update_futures_contracts", ["python", "scripts/update_futures_contracts.py", "run"]),
    # r1866: the leg above answers "did the panel move", never "who writes this panel, how
    # often, or which day's panel picked the contracts" -- and 418 files sit on disk of which
    # 83 never printed a bar and 327 are expired tails nothing will extend again. This leg
    # derives that census and the pick rule from the writer's own face plus its own
    # live_symbols() (imported, not copied), so the provenance answer moves with the
    # producer instead of with this file. ~1s, no network, reads the panel only.
    ("futures_panel_provenance", ["python", "scripts/futures_panel_provenance.py"]),
    # r1887: the census says 83 contract files never printed a bar and stops there. Each one
    # is now classified by *why* (not listed yet / expired before the oldest bar we hold /
    # expired inside our window), and the inside-window group is the only one a backfill
    # could serve. A probe of that group plus two positive controls (dead names we DO hold)
    # answers it: every probed name comes back null while the controls come back with the
    # bar counts on disk. The probe is carried forward while the header-only set is
    # unchanged, so this leg stays offline. ~0.3s, no network.
    ("futures_panel_gaps", ["python", "scripts/futures_panel_gaps.py", "--write"]),
    ("futures_book_marks", ["python", "scripts/futures_book_marks.py", "run"]),
    # r1778: the paper re-read the ticket under the book's 8% vol target and printed the
    # fraction the eye skips -- one IC lot hedged to the discount is 9.00% of a 1,000,000
    # book, so the 8% budget buys zero whole lots while the ticket holds four (4.5x the
    # budget). This leg turns that into an integer face: the capital ladder, the target
    # ladder, the capital x target grid, and the same cell read as a hard cap, a nearest
    # integer and the ticket's own size -- which are 0, 1 and 4 lots. It reads SIZING.json
    # and the ledger's ticket line; it re-derives no volatility and judges nothing.
    # ~1s, no network, adopts nothing.
    ("idx_fut_carry_capital_ladder", ["python", "scripts/idx_fut_carry_capital_ladder.py", "run"]),
    # r1779: the ladder refused to choose, and a face that refuses to choose is re-decided
    # by every reader. This leg writes the ADOPTION (road A: keep the 8% standard, raise
    # the capital, read the target as a hard cap) and what it returns at the desk's capital
    # -- 0 lots, first rung 1,125,012 (IC) / 1,152,040 (IM), the desk's 4 lots marked
    # out-of-ruler and left untouched. Reads the ladder face only; ~0.1s, no network.
    ("idx_fut_carry_sizing_spec", ["python", "scripts/idx_fut_carry_sizing_spec.py", "run"]),
    # r1780: the ruler's zero was arithmetic, not an instruction -- nobody can act on
    # "0 lots" and the desk's four rode beside it. This leg publishes the funding line
    # (IC 1,125,012 / IM 1,152,040 to open at all; 125,012 / 152,040 short of it), adopts
    # WITHDRAW_FROM_TICKET once, and relabels -- never rewrites -- the forward paper series
    # as FUNDED_BY_A_LARGER_CAPITAL. r1781 puts that sentence on the reader's page. Reads
    # the sizing face; ~0.1s, no network, rewrites no ledger line.
    ("idx_fut_carry_open_capital", ["python", "scripts/idx_fut_carry_open_capital.py", "run"]),
    # r1819: every rung above is priced by ONE ruler -- the 8% vol target -- and the book
    # had never asked whether a broker's initial margin could be the thing that actually
    # sets the lot. It cannot, and this leg is the proof: the margin arm needs a 90.6%
    # (IC) / 95.5% (IM) initial rate to overtake the vol rung, ~4x stricter than anything
    # a broker charges; the worst measured intraday move (-8.91% IC, -9.45% IM) is an
    # order of magnitude away from a call. Reads the ladder + open-capital faces and the
    # futures panel; ~0.3s, no network, rewrites no ledger line.
    ("idx_fut_carry_margin", ["python", "scripts/idx_fut_carry_margin.py", "run"]),
    # r2094 priced the always-on carry on three rulers and r2096 asked whether the roll-day
    # accounting each ruler rests on is supported. Both published faces with no leg here, so
    # the two inputs the decision face reads most directly trailed the panel by a session
    # (r1282's orphan class: a face nobody re-derives quotes last week's numbers while every
    # page stays green). Same two-state contract as r2091/r1850: moved panel bytes say STALE
    # (this leg pays one write), identical bytes with different numbers say CHECK_FAILED.
    ("idx_fut_carry_always_on_price",
     ["python", "scripts/idx_fut_carry_always_on_price.py", "check"],
     ["python", "scripts/idx_fut_carry_always_on_price.py", "run"]),
    ("idx_fut_carry_roll_step_reversal",
     ["python", "scripts/idx_fut_carry_roll_step_reversal.py", "--check"],
     ["python", "scripts/idx_fut_carry_roll_step_reversal.py"]),
    # r2095 answered "how big can this book get" with 468/752 lots at the 1% line and then
    # had no leg here -- its panel moved two sessions while the face still said the size of
    # a book priced on the 23rd (the decision face reads this one, so its cutoff was the
    # laggard). Same two-state contract: moved panel bytes say STALE (one write), identical
    # bytes with a different lot count say CHECK_FAILED. ~0.5s, no network.
    ("idx_fut_carry_capacity_lots",
     ["python", "scripts/idx_fut_carry_capacity_lots.py", "check"],
     ["python", "scripts/idx_fut_carry_capacity_lots.py", "run"]),
    # r2097 published the one decision the five carry faces above add up to (IC can be
    # reported on a 0.03pp ruler spread, IM on none, and neither is orderable -- capital
    # for IC, unset accounting for IM) and then had no leg on this chain, so the answer
    # could sit on last week's panels while every page quoting it stayed green (r1282's
    # orphan class, the same gap r2097 was written to close). It reads the risk / ladder /
    # sizing / open-capital / margin faces and re-derives none of their arithmetic. Same
    # two-state contract as r2091: moved upstream bytes say STALE (this leg pays one
    # write), identical bytes with a different answer say CHECK_FAILED (a re-run would
    # only hide it). ~0.2s, no network, rewrites no ledger line.
    ("idx_fut_carry_decision_face",
     ["python", "scripts/idx_fut_carry_decision_face.py", "check"],
     ["python", "scripts/idx_fut_carry_decision_face.py", "run"]),
    # r1932: the carry book and the ETF core are two ways to be long with the same money,
    # and nothing priced the swap. This leg answers "how much ETF core does one hedged
    # futures lot replace" on three rulers at once (risk budget / per yuan of the funding
    # rung / per unit of notional) and prints the two published volatility readings side by
    # side instead of averaging them. Verdict today: one IC lot risks 89,958 CNY a year =
    # 112.5% of the 8% budget = 85.7% of the ETF book's risk, and returns 9.65% per yuan of
    # its 1,124,479 rung (Sharpe 1.21) against the ETF book's 11.16%/10.50% (Sharpe 1.10) --
    # better per yuan, 1.12x the capital, so not buyable today. The volgate face refreshes
    # later in this chain, so the page prints every input's own cutoff, never one session.
    ("capital_substitution",
     ["python", "scripts/capital_substitution.py", "check"],
     ["python", "scripts/capital_substitution.py", "run"]),
    # r1136: the futures TSMOM sleeve was measured on 10-27 (standalone Sharpe 0.27, but
    # 50/50 with the ETF book 1.059 vs 0.98 alone at a smaller drawdown) and there was no
    # daily face for it -- the "produced but never read" class this repo keeps recording
    # (r1108). It rides immediately behind the panel it reads so the target weights can
    # never be older than the futures bars. ~2s, no network, no judge, shadow only.
    ("futures_tsmom_signal", ["python", "scripts/futures_tsmom_signal.py", "run"]),
    # r1137: the sleeve face published ONE blend point (50/50). A single weight is a single
    # decision sequence (r1262), and a heavier sleeve weight also lowers total risk, so the
    # raw CAGR column alone reads as "worse" (r1291). This leg republishes the whole overlay
    # axis with an equal-risk reading beside it, straight off the panels the two legs above
    # already refreshed. ~10s, no network, no judge, selects nothing.
    ("futures_overlay_sweep", ["python", "scripts/futures_overlay_sweep.py"]),
    # r1140: the band leg above showed 86-92% of the sleeve's turnover is structural
    # (entries/exits/sign flips), so a no-trade band is a two-sided loss. This leg attacks
    # the flip itself: two damping mechanisms x two thetas x two lookbacks, each priced on
    # the full cost ladder at the book's published weight, with the exposure spread and a
    # fragility flag published beside the win. ~15s, no network, no judge, selects nothing.
    ("futures_overlay_fliprate", ["python", "scripts/futures_overlay_fliprate.py"]),
    # r1141: the flip-rate leg above found its win on ONE decision sequence, which is
    # exactly the shape r1325 recorded as unsafe (a single sequence can be a phase, not an
    # effect). This leg re-prices the same two arms across 13 paths -- era split, two
    # execution lags, and one leave-one-variety-out panel per variety -- against an
    # adoption rule frozen in the script, and the gate publishes ADOPT/REJECT per arm from
    # the measured cells. ~25s, no network, no judge; decides nothing by itself.
    ("futures_overlay_fliprate_paths", ["python",
                                        "scripts/futures_overlay_fliprate_paths.py"]),
    # r2170: same shape as update_futures / update_heat above -- `data_lane_freshness`
    # had already declared `taken_over=repo<-bm-c` (owner bm-a silent 206.6h, threshold
    # 120min) while the bare call printed "takeover refused: no --takeover flag" every
    # round, so the 11-member repo-rate panel sat one trading day behind and the cash
    # leg priced it. The permission was granted; nobody exercised it. --takeover keeps
    # the guard intact: a revived bm-a (heartbeat fresher than TAKEOVER_STALE_MIN) still
    # owns the lane and this call goes back to an honest no-op.
    ("update_repo", ["python", "scripts/update_repo.py", "--takeover"]),
    ("update_options", ["python", "scripts/update_options.py"]),
    ("update_moneyflow", ["python", "scripts/update_moneyflow.py"]),
    # r2509: the parallel datacenter panel (r2507) existed but nothing ever wrote
    # it again -- the r1282 orphan shape, one bar behind by the time a reader
    # arrives. `check` reads the panel's own tail against the official calendar
    # (no network, ~0.4s for 5k files) and prints STALE only when the complete bar
    # is missing, which is what buys the snapshot half (r1850). This does NOT
    # touch data/moneyflow/per: the primary panel stays frozen at 2026-11-20
    # because appending here would move its max-tail cutoff past a 9-session hole.
    ("moneyflow_dc_forward",
     ["python", "scripts/update_moneyflow_dc.py", "check"],
     ["python", "scripts/update_moneyflow_dc.py", "snapshot"]),
    ("update_sina_mf", ["python", "scripts/update_sina_mf.py"]),
    # Both panel lanes are bm-b's (R31 lane law). bm-b's heartbeat has been silent
    # for days while these legs ran, so the chain passes the standing --takeover
    # consent r1276 established: the flag is only half the gate -- each script still
    # refuses unless the owner heartbeat is stale by >= TAKEOVER_STALE_MIN, so a
    # healthy bm-b keeps ownership and this machine just prints its honest no-op.
    ("update_astock_daily", ["python", "scripts/update_astock_daily.py",
                             "--takeover"]),
    # r1936: the residual veto layer (r1865's black-list shape of the residual signal:
    # dropping the top 20% by 20-day residual beat both the whole pool and a random 20%
    # drop by +0.24%/rebalance, t=3.46) was published straight to results/ in r1865 and
    # then never written again -- the r1282 orphan class, one bar behind by the time
    # anybody read it. It reads this same astock panel, and a full re-derivation walks
    # 5k CSVs (~6 min), so it gets the check-then-pay shape: the probe samples 40 files
    # for the panel's reachable frontier (~0.3s) and only the word STALE buys the rebuild.
    ("astock_resid_veto_layer",
     ["python", "scripts/astock_resid_veto_layer.py", "check"],
     ["python", "scripts/astock_resid_veto_layer.py", "run"]),
    # r2483: r2482 published the face that says what a 75%-written panel does to the
    # veto list (the hole looks random; the list drops to 3/4 reproducible, and the
    # short cross-section only removes 14.7% instead of 20%) and then stopped -- the
    # same orphan shape one round after fixing it for its upstream. It now rides
    # directly behind the veto face and compares two JSON faces, never the panel:
    # a different evidence cutoff is STALE (the chain pays the ~25s rebuild), the
    # same bar with a different count of *eligible* names is a FAILED check (not
    # age -- a rebuild would hide the contradiction), and an absent face either side
    # is "face missing" so "I cannot compare" never reads as clean.
    ("astock_veto_coverage_noise",
     ["python", "scripts/astock_veto_coverage_noise.py", "check"],
     ["python", "scripts/astock_veto_coverage_noise.py", "run"]),
    # r2353: r2351 published the gap-cut census (the strongest bucket: a limit-up name
    # that opens >2% below the previous close nets +0.90%/session) and stopped there.
    # That leg is a same-session round trip, which an A-share T+1 account cannot own, and
    # its per-event t=40.6 counts clustered names as independent draws. This face prices
    # the legal exit, the daily basket and the era split, and its probe asks the PANEL
    # (not its own page) whether it is old -- the r1935 shape, so a new bar re-runs it
    # instead of leaving a stale verdict that reads like a fresh one.
    ("limitup_gapdown_t1_rule",
     ["python", "scripts/limitup_gapdown_t1_rule.py", "--check"],
     ["python", "scripts/limitup_gapdown_t1_rule.py", "run"]),
    ("update_etf_daily", ["python", "scripts/update_etf_daily.py", "--takeover"]),
    # The wide panel (1,724 files) is the price universe of every ETF study and of
    # the production book, but its refresh leg was never wired in: r1257 pulled it
    # once by hand and the panel then sat frozen at that Friday while every
    # downstream face kept computing on it. Runs after the five-member leg because
    # it is the wider face of the same session.
    # r1556: tonight's session does not exist on the history face until tomorrow
    # morning, so every face priced off this panel -- ticket, book NAV, CEO page --
    # read yesterday's close from 15:30 until the next pull (the same gap r1511
    # closed for the core-48). The batch quote face carries it minutes after the
    # close; --quote-only is one request per 60 symbols and only walks the symbols
    # still behind. It runs first so the full leg below either tops up history or
    # returns fast on an already-current panel, never leaving the tail a day behind.
    ("update_etf_wide_quote", ["python", "scripts/update_etf_wide.py",
                               "--quote-only"]),
    ("update_etf_wide", ["python", "scripts/update_etf_wide.py", "run"]),
    # r2049: the cash shelf pair answers "how many sessions does the ticket need, and is
    # the wait paid?" -- and neither had a leg (r1282's orphan class: fresh only on the
    # nights a session typed the command, and the last such night priced 2026-11-20 while
    # the panel had moved to 11-23). They read the same wide panel the leg above just
    # refreshed, so they ride behind it. Both now classify a moved panel tail as STALE
    # (r1934) rather than folding it into CHECK FAILED, which is what makes the
    # check-then-pay shape honest here: a quiet round costs the check (~5s / ~1s) and only
    # the word STALE buys the ~37s / ~40s rebuild.
    ("cash_shelf_build_out_plan",
     ["python", "scripts/cash_shelf_build_out_plan.py", "--check"],
     ["python", "scripts/cash_shelf_build_out_plan.py", "run"]),
    ("cash_shelf_inflight_carry",
     ["python", "scripts/cash_shelf_inflight_carry.py", "--check"],
     ["python", "scripts/cash_shelf_inflight_carry.py", "run"]),
    # r2052: r2051 measured what the 1% band leaves behind and closed with "not harvestable
    # without foresight". The mirror side *is* buyable, so it gets its own face: buy the K
    # members furthest below their own 20-bar median at the next open, pay both trips, and
    # print the rich side beside it so the reader sees the sign of the ordering. The check
    # re-derives and says STALE on drift, so a new bar buys the ~6s rebuild.
    ("cash_shelf_catchup_rotation",
     ["python", "scripts/cash_shelf_catchup_rotation.py", "--check"],
     ["python", "scripts/cash_shelf_catchup_rotation.py", "write"]),

    # r2080: four faces published between r2073 and r2079 were born as orphans -- outside the
    # chain and outside the suite, so a new bar would never have moved their numbers again
    # (r1282 orphan class / r1850 "a guard that only recomputes itself"). Each rides
    # check-first: drift says STALE and buys one rebuild, a real disagreement stays red.
    ("etf_book_cap_trim_toll",
     ["python", "scripts/etf_book_cap_trim_toll.py", "--check"],
     ["python", "scripts/etf_book_cap_trim_toll.py", "run"]),
    ("etf_book_cap_beta_power",
     ["python", "scripts/etf_book_cap_beta_power.py", "--check"],
     ["python", "scripts/etf_book_cap_beta_power.py", "run"]),
    ("capital_marginal_road",
     ["python", "scripts/capital_marginal_road.py", "--check"],
     # r2325: the refresh used to say "run", a subcommand this script has never had
     # (its CLI is --check/--selftest, the bare call is the run) -- so every STALE
     # leg paid a 0.1s rc=2 and stayed red (r1850: the repair contract is the word).
     ["python", "scripts/capital_marginal_road.py"]),
    ("etf_book_dividend_credit",
     ["python", "scripts/etf_book_dividend_credit.py", "--check"],
     ["python", "scripts/etf_book_dividend_credit.py"]),
    # The production book's two live faces ride right behind the panel leg they read.
    # etf_book_forward appends one mark per new bar (idempotent; exit 3 freezes the
    # ledger instead of rewriting history) and etf_book_order re-emits the executable
    # ticket. Both were hand-run only until r1275, so the accrual depended on a session
    # remembering to call them -- r1267, r1269 and r1273 each named that as owed.
    ("etf_book_forward", ["python", "scripts/etf_book_forward.py"]),
    # r1404: right after the leg that WRITES the ledger, the one that asks whether the
    # file can be read at all. On 2026-11-07 the committed ledger was not valid JSON for
    # four hours (a line-level resolution spliced two documents together: one missing
    # comma, two repeated keys, a conflated run record) and every reader -- ticket, CEO
    # page, settle audit, re-derivation -- died at open while nothing went red. The guard
    # scans the published faces under results/ (scratch dumps excluded by the underscore
    # convention) for parse errors, repeated keys and non-UTF-8 encodings; ~45s, read-only,
    # exit 0 clean / 1 findings / 2 mechanism.
    ("json_face_guard", ["python", "Tools/json_face_guard.py"]),
    # r1917: the same question, asked of the chain itself. `chain_writer_audit` answers "is
    # there a leg that REGENERATES this face" for every check-only leg, and it had been run by
    # hand in r1471/r1594/r1618 and never since -- so its own published face said 300 legs while
    # the chain had 318: the auditor was itself an unowned face, and the r1322 gap reopened
    # under it without anybody noticing. Read-only over Tools/s6_chain_bmc.py + the readers'
    # sources (~30s, no repricing); the verdict is CHECK_WITHOUT_WRITER plus the count of faces
    # whose freshness nothing on the chain owns.
    ("chain_writer_audit", ["python", "Tools/chain_writer_audit.py"]),
    # r1917: the ratchet. `--check` is rc1 ONLY for a check-only face that is not in the
    # published baseline (and for a leg count that moved without republishing), so the 13
    # known ones stay a disclosed list while the 14th copy of r1471 goes red in the round it
    # arrives. Without this leg the audit was a document; with it, "nothing regenerates this
    # face" cannot be added quietly.
    ("chain_writer_audit_check", ["python", "Tools/chain_writer_audit.py", "--check"]),
    # r2168: the third question about the chain's own readings. chain_writer_audit asks "can
    # anything regenerate this face"; this one asks "would this face TELL the chain to
    # regenerate it". A check that describes a moved input as "drifted" and never says STALE
    # is invisible to run_leg, so the face it guards stays green on any world (r1850/r1934):
    # etf_book_tail_dependence sat on the 2026-10-30 panel for 19 bars that way. `--check`
    # re-derives the candidate list from the LEGS table and the sources in 0.3s, and names
    # the legs that left or joined -- a check learning the word is a fix, not a defect. Only
    # the 24s full probe is paid when a script actually moved.
    ("chain_contract_word_audit",
     ["python", "scripts/chain_contract_word_audit.py", "--check"],
     ["python", "scripts/chain_contract_word_audit.py"]),
    # r2842: the other half of the same table. The writer audit prices the 317 legs that
    # have a writer to buy; the remaining 262 have none, so a red there can never be paid
    # and nothing has ever asked which of them are red. The sweep is 10-20 minutes, so the
    # refresh is a detached single-flight launcher (r2194/r2679: a foreground sweep dies
    # with the caller, and a chain refresh that times out pays nothing). `--check` is static
    # (~0.3s) and says STALE on a moved table, a moved script digest, or an INCOMPLETE
    # sweep -- the last one keeps the chain paying the next slice instead of reading a
    # half-priced red list.
    ("chain_contract_checkonly_audit",
     ["python", "scripts/chain_contract_checkonly_audit.py", "--check"],
     ["python", "Tools/run_checkonly_sweep_detached.py"]),
    # r1992: the other half of the same question. chain_writer_audit asks "does anything
    # regenerate this face"; face_orphan_census asks "can a fresh clone open the face a
    # committed reader names" -- r1783's defect, which r1990 published as a face and left
    # off the chain, i.e. fresh only on the days a human typed the command (r1322 shape).
    # Its `check` re-derives from the worktree and prints STALE on a moved citation set or
    # a republished face, so a quiet round costs ~5s and a new reader's face is classified
    # in the round it lands. ~1360 citations, no network.
    ("face_orphan_census",
     ["python", "scripts/face_orphan_census.py", "check"],
     ["python", "scripts/face_orphan_census.py", "run"]),
    # r1366 (r1365's own owed item 2): when the forward leg freezes on a drift, the
    # next question is whether a PUBLISHED bar was rewritten or whether the newest
    # bar's panel was still filling -- and until now that question was answered by a
    # session, one or two rounds later, by hand. It rides directly behind the leg it
    # explains so a freeze is classified in the round it happens. Read-only by
    # construction: it never writes the ledger, never re-runs the engine, never touches
    # data/. ~2s. Exit 0 on all three verdicts (no_drift / provisional-only /
    # settled_bar_drift) because a classified freeze is an observation, not a fault;
    # `check` re-derives the stored verdict instead of trusting it.
    ("etf_book_settle_audit", ["python", "scripts/etf_book_forward_settle_audit.py", "run"]),
    # The card is the headline face and the ticket the executable one; both are sold as
    # "the production book". r1290 found the card stranded a full refresh behind (priced
    # 2026-10-23/stale_feed while this ticket was already 2026-10-26/current) because only
    # the ticket was on this chain -- the same orphan-face class as r1257's panel. Card
    # first, ticket second: the ticket's card_agreement block reads the card back.
    # r1310: the question a funder asks before the capacity one -- after the four liquid
    # exposures an account could just hold (gold / Nasdaq QDII / CSI300 / bond), does the
    # book still have an intercept? Regresses the published book's daily returns on those
    # four, with an IS/OOS walk-forward column, and prints the span arms' own risk beside it
    # so a raw-CAGR contest cannot credit the benchmark for taking more risk. Rides the
    # chain for the same reason the capacity face does: a hand-run audit is a face that
    # silently ages (r1257/r1290/r1291/r1293/r1295 class). ~90s, no network.
    ("etf_book_spanning", ["python", "scripts/etf_book_spanning.py"]),
    # r1630: this face had NO leg at all, so `page_window` -- the window every other number
    # on the page lives in -- sat on 2026-10-26 while the header printed 2026-11-12: the
    # page printed both dates one after the other and nothing on the chain could see it
    # (r1621/r1628 family one floor down; no leg is worse than a check-only leg). The
    # rebuild is not cheap (three engine cells + a 200-draw null), so the leg asks the cheap
    # question first, off the leg above: has that panel moved past the bar this face already
    # prices? Equal bar -> 0.0s no-op; moved bar -> one rebuild a session.
    ("etf_book_pre2020_write", ["python", "scripts/etf_book_pre2020.py", "refresh"]),
    # r1621: the page's `universe_lock` section ("what could a 2020 starter have bought?") is
    # read by the page but no leg ever re-ran its producer -- the section-bar audit named it
    # one of six sections with no chain leg at all, and it sat on 2026-10-30 while the page
    # header printed 2026-11-12 (the r1471 family one floor up: a check leg would only prove
    # the face still agreed with the world it was built in). The `refresh` gate asks the panel
    # question off the leg above, which loads the identical panel (P.prep_panel) and publishes
    # its last bar: equal bar -> 0.0s no-op, moved bar -> rebuild (~2min, once a session).
    ("etf_book_universe_lock_write",
     ["python", "scripts/etf_book_universe_lock.py", "refresh"]),
    ("etf_book_universe_lock",
     ["python", "scripts/etf_book_universe_lock.py", "--check"]),
    # r1335 / E207: the book's six SIGNS are exactly this panel's full-sample IC signs, so
    # every number the legs below publish rests on a direction chosen after the fact. This leg
    # prices the honest arm (signs from already-realised windows only) so the caveat the card
    # now prints is re-derived with the panel instead of quoted from a hand run (r1290 class).
    # ~110s, offline. Ordered BEFORE production: the card reads its artifact.
    ("etf_sign_pit", ["python", "scripts/etf_sign_pit.py", "run"]),
    # r1336 / E208: the leg above says the signs were read off the sample; this one prices
    # HOW MUCH that reading is worth by running all 2^6 sign sets on the same panel -- the
    # production signs rank 6th of 64 against a median arm of -1.63%/yr. Same r1290 reason:
    # the number the card quotes has to be re-derived with the panel, not quoted from a hand
    # run. ~82s, offline, deterministic (one panel load, then one engine call per sign set).
    ("etf_sign_enum", ["python", "scripts/etf_sign_enum.py", "run"]),
    # r1337 / E220: the leg above ranks the 64 sign sets on ONE window; this one splits that
    # window and asks whether the ordering survives the split -- so "rank 6 of 64" cannot be
    # quoted without the transfer number beside it. ~100s, offline, deterministic (same panel
    # load, same engine; sub-period numbers read off the same trading path).
    ("etf_sign_stability", ["python", "scripts/etf_sign_stability.py", "run"]),
    # r1940 / E-20261122-r1940: E207/E222 called the production sign set hindsight (it IS the
    # full-sample IC set) and E223 ranked it 6 of 64. Neither asked whether the six directions
    # were knowable WITHOUT the panel -- and each direction is the textbook direction printed in
    # its own factor docstring, so the production arm and the prior arm are the same object. This
    # leg re-prices the choice off the 64-arm table the leg above writes: what peeking (IS-best)
    # pays out of sample against the median arm, and whether the prior arm is top-quartile in
    # BOTH halves. It reads only that table, so it is a (check, run) pair: 0.1s when settled, and
    # it only re-derives when etf_sign_stability's arms move (the drift text says STALE).
    ("etf_sign_prior", ["python", "scripts/etf_sign_prior.py", "check"],
     ["python", "scripts/etf_sign_prior.py", "run"]),
    # r1339 / E227: both legs above rank the 64 sign sets at ONE cell (R20 x 12 names), but
    # 20 and 12 were themselves picked on the sample -- the walk-forward on this line selects
    # among N3/5/8 x R10/20/40. This leg runs all 64 arms at three declared cells and asks
    # whether each factor's own direction survives the cell choice; it is what stops "rank 6
    # of 64" from being quoted as a property of the factors. ~180s, offline, deterministic.
    ("etf_sign_cells", ["python", "scripts/etf_sign_cells.py", "run"]),
    # r1341 / E229: the attribution above leaves two quotable directions; a reduced book
    # built from only them is the construction claim that has to be priced, across the full
    # 9-cell grid (two arms per cell). ~60s after the panel is warm, offline, deterministic.
    ("etf_lowvol_book", ["python", "scripts/etf_lowvol_book.py", "run"]),
    # r1345 / E236: the three sign legs above price a per-factor IC sign and all 64 vectors
    # on one window, but an operator picks ONE vector from history and runs it. This leg
    # prices that procedure (trailing-Sharpe re-selection, 3 reselect x 2 lookback x 2 cells)
    # against the equal-weight control, so "rank 6 of 64" cannot be quoted as if the ranking
    # were reachable live. ~150s, offline, deterministic (one panel load, 64 engine calls/cell).
    ("etf_sign_pit_combo", ["python", "scripts/etf_sign_pit_combo.py", "run"]),
    # r1587: the card EMBEDS the drawdown band (its table rows are the block face's own
    # numbers), but the only block leg (`block_length`) sat ~320 steps LATER -- so every
    # cycle that rebuilt BLOCKS-<bar>.json left the card quoting the previous bar's band,
    # and the "E246 band reaches both trading pages" leg went red until production was
    # re-run by hand (2026-11-12: card 16:11 read BLOCKS-11-11, blocks rebuilt 17:04).
    # Same class as E569: writer before the consumer that EMBEDS it, not just its judge.
    # Idempotent and 1s when the face already exists; it builds it once when it is missing.
    ("etf_book_block_write", ["python", "scripts/etf_book_nav_envelope.py", "blocks"]),
    ("etf_book_production", ["python", "scripts/etf_book_production.py"]),
    # must run AFTER production (it reads the card + payload production writes) and before
    # the page that quotes the book: a face with no producer freezes on the card it was
    # written against, which is exactly how the r1220 mismatch verdict survived r1221's fix.
    ("etf_book_causal_headline", ["python", "scripts/etf_book_causal_headline.py", "run"]),
    # r1224 / E341: the rebuild face answers the question the card's reader actually has --
    # whether the 1.14pp one-bar price can be earned back by a causal rule. It reads the
    # card's two arms as controls, so it belongs after production; ~60s, offline, deterministic
    # (one panel load, 24 engine calls).
    ("etf_book_causal_rebuild", ["python", "scripts/etf_book_causal_rebuild.py", "run"]),
    # r1226 / E26: the rebuild closed the question of earning that price back, so the only
    # channel left is the one that exists between the decision close and the fill open -- the
    # overnight gap. Priced here, before the page that quotes the book reads it; ~150s,
    # offline, deterministic (one panel load, 24 engine calls).
    ("etf_book_overnight_gap", ["python", "scripts/etf_book_overnight_gap.py", "run"]),
    # r1227 / E27: information is exhausted (E25 rebuild, E26 gap), so the last candidate is
    # the fill mechanic -- the same delta through k consecutive opens. Deterministic, ~50s.
    ("etf_book_open_slicing", ["python", "scripts/etf_book_open_slicing.py", "run"]),
    # r1237 bm-a / E29: the gate is only on the way in. The ranking screens every name on a
    # 20-bar turnover gate and no face checked that same number on the sell bar, so the book
    # could be holding names it would not be allowed to buy. Reads the exit bar's own gate
    # reading for every position the declared arm holds, prices the wait to the first
    # qualifying bar (censored positions reported, never scored as zero). ~30s, offline.
    ("etf_book_exit_liquidity", ["python", "scripts/etf_book_exit_liquidity.py", "run"]),
    # r1238 bm-a: the sibling leg above prices the exits that waited for the gate to clear and
    # reports the ones that never did as outside_cap with no price attached (109 of 3,924).
    # This leg prices that tail -- first print after the exit, no gate, silent names kept as
    # open_at_end -- and refuses its verdict unless the imported census reproduces the totals
    # the sibling face published. Must run after exit_liquidity: it imports its rows. ~10s.
    ("etf_book_forced_hold", ["python", "scripts/etf_book_forced_hold.py", "run"]),
    # r1238 bm-a: every cost number on the shelf is a RATE per side (8bp + sqrt impact) and a
    # rate has no floor, while a real brokerage charge does (a 5 CNY minimum per trade on most
    # retail accounts). At this rule's trade sizes the floor is not negligible, so the published
    # return is unreachable below ~68k CNY -- and above ~217k the same 8bp model is 5.5bp/side
    # too expensive. Both halves are priced on the published weight path. ~2min, offline.
    ("etf_book_min_capital", ["python", "scripts/etf_book_min_capital.py", "run"]),
    # r1246 bm-a: the whole universe is chosen by one number (20-day median turnover
    # >= 20M) and until now that cut was assumed, never swept inside this book. This leg
    # prices the same panel/ranking/grid at six gates on the arm the card calls tradable,
    # with the 20M arm required to reproduce the published declared cell (control) or the
    # verdict is CANNOT_JUDGE. ~90s, offline, deterministic.
    ("etf_book_entry_gate", ["python", "scripts/etf_book_entry_gate.py", "run"]),
    # r1230 bm-a: depth and duration are different risks. Every other face prices the fall;
    # this one prices the wait (underwater episodes, per-entry recovery horizon with censored
    # entries kept, forward 1/2/3 calendar-year returns). ~80s, offline, deterministic -- it
    # runs the production cell through the production engine and must reproduce it to 5e-5.
    ("etf_book_underwater", ["python", "scripts/etf_book_underwater.py", "run"]),
    # r1622: the face that prices "how much is the card's one bar of the future worth" was on
    # no chain leg at all -- not a writer, not even a check -- so the page's look-ahead section
    # sat on the 2026-10-30 panel while the header above it priced 2026-11-12 (r1617 counted it
    # among the five sections "no chain leg ever reran"). Its own `--check` re-derives the
    # verdict from the arms the file already published, i.e. it is green on any panel, so the
    # writer has to ask the panel source: `update_etf_wide` publishes the cutoff of the very
    # CSVs `_load_prices` reads. Equal bar -> REFRESH_NOOP (~0.05s); moved -> rebuild (~79s,
    # deterministic, offline). The check then re-derives the whole ladder and both deltas.
    ("etf_book_lookahead_write", ["python", "scripts/etf_book_lookahead_audit.py", "refresh"]),
    ("etf_book_lookahead", ["python", "scripts/etf_book_lookahead_audit.py", "--check"]),
    # r1366: the carry split answers "how much of the quoted return is repo interest",
    # and it must be priced on the same bar as the ticket it explains. Hand-run only
    # until now -- r1366 found it frozen on 2026-10-29 (base cell 11.33%) while that
    # day's ticket already read 11.19%, i.e. the same orphan-face class as r1257
    # (wide panel), r1290 (card), r1291 (width face) and r1295 (capacity): a face
    # refreshed by hand reads as current to every reader that only checks existence.
    # r1367: and it runs BEFORE the ticket, because the ticket now quotes the split --
    # behind it, every chain run would have the executable sheet reading yesterday's
    # decomposition of today's headline (the r1290 two-days-one-sheet class, moved into
    # the sheet itself). ~5s on the warmed panel, no network.
    ("etf_book_return_regime", ["python", "scripts/etf_book_return_regime.py", "run"]),
    # r1172: five tickers are not five bets. The ticket below quotes this face verbatim in
    # its limitations block, so the leg must run FIRST -- behind it, the executable sheet
    # would print the previous bar's concentration beside today's weights (the r1290 /
    # r1367 two-days-one-sheet class). ~1s, no network, single writer.
    ("etf_book_bets_face", ["python", "scripts/etf_book_bets_face.py", "run"]),
    # r1190 / E298: five tickers are not five bets -- and five names are not five sources of
    # return either. This face splits the book's own P&L by symbol (the replica must match the
    # engine's equity bit for bit or it refuses to publish) and re-prices the book with the top
    # names, then with their whole asset class, deleted from the universe. Cost is the panel
    # build (~30s) plus five book runs (~1s each), no network. Runs before the ticket so the
    # executable sheet can quote a same-bar concentration reading instead of a stale one.
    ("etf_book_concentration", ["python", "scripts/etf_book_concentration.py", "run"]),
    # r1570: the sheet below now prints the yearly gate's ADMISSION verdict (may this book
    # take new capital?) and, beside it, the five-phase adjudication of the same book. Both
    # faces had many readers and no scheduled producer -- the r1282/r1471 class, caught live
    # today: YEAR-GATE.json was last written 06:28 by hand while the ledger was on 11-11, and
    # the phase face had no reader at all until this sheet. Producers go before the consumer.
    # The yearly gate judges its own age against the OFFICIAL calendar (E136: never its own
    # data); the phase face judges itself against the gate, because the two are printed as
    # one comparison and a bar between them turns a book difference into a rebuild artefact.
    # Each probe is two JSON reads; the rebuild (gate ~1-2 min, phases ~54s) is paid only on
    # a literal "stale", never to make a contradiction go away.
    ("year_gate_write",
     ["python", "scripts/etf_book_year_gate.py", "check"],
     ["python", "scripts/etf_book_year_gate.py", "run"]),
    # r1934: r1930 turned every candidate's yearly concentration from percentage points into
    # money and priced the distance to the gate line. It was published straight to results/
    # with no chain leg and no smoke leg, so the r1282 orphan class applied from birth: the
    # page would keep quoting 2026-11-22's top-2 shares while the gate it reads reprices every
    # time the panel grows. It reads YEAR-GATE.json, so it stays immediately after its writer.
    ("year_concentration_money",
     ["python", "scripts/etf_book_year_concentration_money.py", "check"],
     ["python", "scripts/etf_book_year_concentration_money.py", "run"]),
    ("phase_gate_write",
     ["python", "scripts/candidate_year_gate_phases.py", "check"],
     ["python", "scripts/candidate_year_gate_phases.py", "run"]),
    # r2736: r2576 asked whether the 2020-01 start window is a boundary artifact and left
    # it open. This face answers it by re-reading the same three books in 12-month years
    # from each phase's own start (no calendar truncation) and by printing how far every
    # calendar year moves across the five weekly grids. It reads the phase receipt above,
    # so it stays immediately after its writer; its check re-runs the engine (~1 min) so a
    # drifted table goes red instead of being quoted.
    ("phase_first_year",
     ["python", "scripts/etf_book_phase_first_year.py", "--check"],
     ["python", "scripts/etf_book_phase_first_year.py", "run"]),
    # r2737: the engine books every bar at the decision weights, so the published curve
    # earns a rebalancing return nobody performs. That face prices the convention gross of
    # cost and says so. Its check recomputes the gap from its own two arms, so a moved
    # panel or a verdict that stops following the numbers goes red here.
    ("rebalance_convention_bias",
     ["python", "scripts/etf_book_rebalance_convention_bias.py", "check"],
     ["python", "scripts/etf_book_rebalance_convention_bias.py", "run"]),
    # r2738: the gross gap above was 0.16pp/yr and its card admitted cost was not repriced.
    # This face charges each arm for the trades it actually needs -- the engine's
    # target-to-target, the daily anchor's per-bar drift, the real book's drift-back -- and
    # proves itself against the engine twice (cost=0 and cost=10bp). Its check re-derives
    # the verdict from the stored arms, so an arm whose net stops following its own gross
    # goes red here.
    ("rebalance_cost_price",
     ["python", "scripts/etf_book_rebalance_cost_price.py", "check"],
     ["python", "scripts/etf_book_rebalance_cost_price.py", "run"]),
    # r2740: the published replay never pays the un-invested slice (port = sum(w*r) with
    # sum(w) = scale <= 1), so the cash sleeve earns zero while a holder can sweep it into
    # GC001. This face charges that coupon on the same decisions and proves itself
    # bit-identical to the published book at cash=False; its check re-derives the carry
    # from the stored arms and refuses a repo panel that moved past the face's cutoff.
    ("cash_carry",
     ["python", "scripts/etf_book_cash_carry.py", "check"],
     ["python", "scripts/etf_book_cash_carry.py", "run"]),
    # r2743: the r2742 face answered "is the A-share reversal edge stock selection
    # or industry rotation" on a panel that kept filling names for three hours
    # after publish -- 30 readings moved while evidence_cutoff stood still, and the
    # old check read all 30 as defects (r2611 family: the ruler measured the wrong
    # thing). The face now stamps a panel digest and panel-check answers the only
    # question the chain needs; a full re-derive is paid once, only when the panel
    # really moved. rc=3 STALE -> one `run`; rc=0 -> nothing to do.
    ("industry_neutral_reversal_panel",
     ["python", "scripts/stock_industry_neutral_reversal.py", "panel-check"],
     ["python", "scripts/stock_industry_neutral_reversal.py", "run"]),
    # r2747: the delivery card is quoted at a 20M floor while its own published
    # capacity is 9.12M -- the card bank wrote the missing question down (r2746) and
    # this face prices it on the card's own ruler: per-decision |dw|/ADV20 on the
    # 12-name / R20 / 8%-vol book, the all-decisions MINIMUM (the card asks for the
    # min, the frontier publishes a p90), and the k=5 square-root toll at 20M.
    # Its check is cheap (input fingerprints + internal arithmetic); the run is a
    # full engine replay and stays in the pool's cadence, not in a 10-minute round.
    ("card12_capacity_toll",
     ["python", "scripts/etf_book_card12_capacity_toll.py", "check"],
     ["python", "scripts/etf_book_card12_capacity_toll.py", "run"]),
    # r2752: the ETF book's capacity (worst decision day, 6.94M at 5% ADV) and the
    # index-futures carry leg's capacity (4.32B at 1% ADV / 5% OI) each had a page
    # and no page had both, so "what do we do with 20M" was a division nobody had
    # written down. This face does only that division -- greedy fill to the higher
    # published rate, each leg capped by its own published reading -- and prints
    # which leg binds. Its check re-reads both faces and goes STALE if either rate
    # or cap moved; ~0.2s, offline, idempotent.
    ("capital_two_legs",
     ["python", "scripts/capital_two_legs.py", "--check"],
     ["python", "scripts/capital_two_legs.py", "run"]),
    # r2754: the 20M split prices two published rates as a weighted average, which is
    # only a book if the two daily series behave like their averages. This face rebuilds
    # both legs from their own engines on one calendar, prints the daily correlation, the
    # blend's own Sharpe/drawdown, and a circular-shift placebo (all n-1 rotations, no
    # seed) so "diversification" has to beat random alignment -- it does not, and the
    # page says so. `check` re-reads the three input faces and goes STALE when any
    # cutoff moves, and refuses a full-window ETF rebuild that misses the published
    # 10.35% through the publisher's own reader. ~70s, offline, idempotent.
    ("capital_two_legs_risk",
     ["python", "scripts/capital_two_legs_risk.py", "--check"],
     ["python", "scripts/capital_two_legs_risk.py", "run"]),
    # r2755: the 5-name ticket prints ONE capacity number (5 x 5% x the weakest slot's
    # MEDIAN 20-bar turnover). A median means half the days sit below it, so the printed
    # number is a one-day-in-two reading -- the 12-name card has said "nine days out of
    # ten" since r2747, the ticket had never measured it. This face walks the gate's own
    # ruler over every decision day, must reproduce YEAR-GATE.json's capacity and live
    # picks bit for bit at the last bar (else JOIN_FAILED, nothing published), and prints
    # the share of days the printed number holds plus the p10 / all-days numbers.
    # ~45s, offline, idempotent; the run only pays when `check` says the face is stale.
    ("live5_capacity_quantiles",
     ["python", "scripts/etf_book_live5_capacity_quantiles.py", "check"],
     ["python", "scripts/etf_book_live5_capacity_quantiles.py", "run"]),
    # r1921: the supply floor refused four candidates with one sentence -- "phase spread wider
    # than the distance to the line" -- measured on FIVE weekly starts, and nothing had ever
    # asked whether five is enough. This face deepens the same generator (same anchor, same
    # 7-day stride) to 40 weeks and prints every depth: the spreads GROW 6-9x (12->118pp) while
    # the margin stays 10-14pp, so "needs more phases" is not the story -- these books take
    # their whole annual shape from one or two years (top-2 shares above 1.0 appear once the
    # other years subtract). The reader now knows the floor's red is a property of the
    # candidates, not of the sampling.
    ("phase_depth_write",
     ["python", "scripts/etf_book_phase_depth.py", "refresh"]),
    ("phase_depth",
     ["python", "scripts/etf_book_phase_depth.py", "check"]),
    # r2395: r2392 asked whether a denominator that does not move with the book's own size
    # makes the Y4 line decidable on the 40 weekly starts. One replay, three denominators:
    # the published reading puts 35/40 phases on one side, the permissive positive-years
    # denominator straddles (22/40, its Wilson band contains 50%) -- the answer does not
    # survive the denominator. The leg asks its own cheap question first (check, 1.2s) and
    # pays the 115s rebuild only on a literal STALE; a face that contradicts itself is
    # refused, never rebuilt (r1934).
    ("y4_denominator_refresh",
     ["python", "scripts/etf_book_y4_denominator.py", "refresh"]),
    ("y4_denominator",
     ["python", "scripts/etf_book_y4_denominator.py", "check"]),
    # r1922: the depth face said what the spread is NOT (too few phases). This one asks what it
    # IS: every weekly start lands at a different point inside its first calendar year, and the
    # gate counts a year with <4 cohorts as partial and keeps it in Y3/Y4. On the SAME 40 starts
    # the spread falls 117.65 -> 56.35pp (keep 0.479; 134->54 and 126->53 on the other two books)
    # once that stub is taken out of the statistic -- but the full-only column still refuses
    # (52-56pp against 14-15pp margins), and the 40 starts collapse to 13-14 distinct full-only
    # readings because they re-bucket the same bars. Writer behind the panel clock, ~3 min only
    # on a literal stale, ~1s check.
    ("phase_stub_write",
     ["python", "scripts/etf_book_phase_stub.py", "refresh"]),
    ("phase_stub",
     ["python", "scripts/etf_book_phase_stub.py", "check"]),
    # r1868: the admission section printed the three-veto ADMIT beside a phase face still
    # reading a demoted ruler, and the sheet told the reader those two verdicts were not
    # adjudicating the same ruler -- a sentence with no way to finish itself. This face
    # puts the SAME three rulers (S1/A1/K1, imported thresholds) on the same five starts.
    # ~51s rebuild, paid only on a literal stale / missing; its probe judges freshness
    # against the gate's own panel bar because the two are printed as one comparison.
    ("phase_admission_write",
     ["python", "scripts/etf_book_phase_admission.py", "check"],
     ["python", "scripts/etf_book_phase_admission.py", "run"]),
    # r1869: the five-point phase face printed its own limit -- five weekly starts are one
    # rebalance block and a sixth start is a sixth coin toss. This leg exhausts the block
    # (25 consecutive bar starts) and prints, per ruler, how far the closest AND the worst
    # refusal sit from the line against how far one bar of start movement moves that same
    # ruler. Two refusals, not one: printing only the closest would let a real refusal hide
    # behind a coin-flip one. Rides behind the phase face it reads (its check compares the
    # five shared starts price-for-price, so a divergence turns this leg red). ~80s on
    # refresh, ~1s check.
    ("start_grid_write",
     ["python", "scripts/etf_book_start_grid.py", "check"],
     ["python", "scripts/etf_book_start_grid.py", "run"]),
    # r1870: the block grid closed with its own limit -- 25 rows are 25 views of one series.
    # This leg asks the same question at the scale a reader actually chooses ("start it this
    # year or next"): 11 annual anchors, and per ruler the one-YEAR step printed against the
    # one-BAR step the grid leg above publishes (read from that receipt, never recomputed).
    # It also carries the money by era off the earliest anchor's level curve. Its check
    # re-derives every anchor verdict and every era share, and matches the one shared start
    # against the block grid on the priced bar. ~60s refresh, ~1s check.
    ("era_grid_write",
     ["python", "scripts/etf_book_era_grid.py", "check"],
     ["python", "scripts/etf_book_era_grid.py", "run"]),
    # r1871: K1 is read on today's picks against today's ADV, so a page that prints the
    # lens could not say what 1,000,000 CNY would have meant in 2015. This leg prices the
    # same five equal slots on every year's own bar (line and lens imported off the gate's
    # decision block) and prints the year the lens started fitting plus the 2015-vs-now
    # capacity multiple. Its check re-derives every ceiling from line*lens/reading, refuses
    # a row that prints an admit flag without a reading, and requires the LATEST-bar row to
    # reproduce the gate's published reading -- a face that no longer agrees says so and the
    # leg goes red. ~45s refresh, ~1s check (row-only, no panel read).
    ("era_capacity_write",
     ["python", "scripts/etf_book_era_capacity.py", "check"],
     ["python", "scripts/etf_book_era_capacity.py", "run"]),
    # r1872: r1871's ceiling is read on the five names the score happened to rank top that
    # year, so a rising ceiling could be a deeper market or just a different ranking. This
    # leg replays the WHOLE roster on every year anchor (a name counts only if it printed a
    # bar within the last week, so dead funds cannot answer with an old median) and splits
    # each era change exactly into names vs depth, per slot. Its check re-derives the split,
    # requires the five-slot capacity to reproduce r1871 row for row, and refuses a face
    # whose cutoff disagrees with its own panel. ~70s refresh, ~1s check (row-only).
    ("era_roster_write",
     ["python", "scripts/etf_book_era_roster.py", "check"],
     ["python", "scripts/etf_book_era_roster.py", "run"]),
    # r1875: r1874 said 2015's refusal was a ranking problem and the obvious fix is to screen
    # picks by depth -- but the buy screen (MIN_AMT 20M at the decision bar) and the capacity
    # ruler (median of the last 20 such medians) are different rulers, so the floor can only
    # act where the two part. Three arms on one engine/window/cost (published, floored,
    # random-fill at the same footprint) price that act. Its check re-derives every capacity
    # row from its own worst ADV and the verdict from the published counts. ~60s refresh,
    # ~1s check (row-only, no panel read).
    ("liquidity_select_write",
     ["python", "scripts/etf_book_liquidity_select.py", "check"],
     ["python", "scripts/etf_book_liquidity_select.py", "run"]),
    # r1876: r1875's reading averaged 84 rebalances across two very different markets. A desk
    # does not care about the average -- it cares whether the rule still holds where the money
    # has been made lately. This face re-runs the same three arms and slices the SAME path at
    # the book's own IS/OOS boundary (2023-12-31), printing each era's substitution share,
    # capacity, paired B-A/B-R and a per-era verdict, plus the yearly trigger counts (a year
    # with rebalances and no trigger is a reading, not a hole). Its check partitions the eras
    # back into the full window and treats a generation gap as a note, not a defect. ~65s
    # refresh, ~1s check (row-only, no panel read).
    ("liquidity_era_write",
     ["python", "scripts/etf_book_liquidity_era.py", "check"],
     ["python", "scripts/etf_book_liquidity_era.py", "run"]),
    # r1877: every capacity face so far prices SIZE as a cost (r1260's impact ladder assumes any
    # size fills). The gate's ruler is not a price, it is a refusal: above 1% of a name's ADV the
    # order is absent, so the rest of the capital sits in cash. This face scales the published
    # slate by f = min(1, cap/lens) per rebalance and prints what respecting the ruler costs.
    # Its check re-derives f for every row and the verdict from the published counts.
    # ~60s refresh, ~1s check (row-only, no panel read).
    ("capacity_shortfall_write",
     ["python", "scripts/etf_book_capacity_shortfall.py", "check"],
     ["python", "scripts/etf_book_capacity_shortfall.py", "run"]),
    # r1891: r1766 printed the ruler's own answer (5pp needs 5,077 bars against 1,662) and
    # left the spend unpriced -- "is 3x the sample a sensible price for this shape?" is a
    # decision the desk has to make, not a number to admire. This leg prices the wait in
    # years, in rebalancings and in money, all from the seat face's own published row; its
    # check re-derives every row and says STALE the moment the upstream cutoff moves.
    # ~1s refresh, ~1s check (no panel read).
    ("target_price_write",
     ["python", "scripts/etf_book_target_price.py", "check"],
     ["python", "scripts/etf_book_target_price.py", "run"]),
    # r1912: r1891 priced the WAIT and left its alternative unpriced -- "then what do I buy
    # instead, and what does it cost when I am wrong" had no face. This leg prices deploying
    # now at the book's own standard error (one-sided 95% floor) and at the realised cost
    # leg, then compares both to the wait's yearly fee. Its check re-derives every scenario
    # and says STALE when either upstream cutoff moves. ~1s refresh, ~1s check.
    ("deploy_price_write",
     ["python", "scripts/etf_book_deploy_price.py", "check"],
     ["python", "scripts/etf_book_deploy_price.py", "run"]),
    # r1471: the ticket below now sizes itself off the EXECUTED account (the positions face)
    # instead of the engine's own never-trimmed book -- but nothing in this chain ever WROTE
    # that face, only checked it ~600 legs later. So the sheet priced off whatever the last
    # hand run left behind: live on 2026-11-09 the ticket read k 0.391439 against an account
    # of k 0.390822 on the SAME bar (CNY 617 apart), which is exactly the "a stale account
    # became the base" failure r1471's guard refuses to print. Write it first, check it below.
    ("positions_ledger_write",
     ["python", "scripts/etf_book_positions.py", "run"]),
    # r2341: the track-record face (r2340) reads the ledger above and the close panel, and
    # until now had no leg at all -- so it kept printing whatever bar it was hand-run on
    # (r1282 orphan class: six other faces ask shape questions about this ledger and every
    # one of them reads a column that is constant by construction). Its check hashes the
    # ledger bytes and the exact panel CSVs it priced from (r1311: a guard that only
    # re-derives itself can never say "I am stale"), so the 0.4s check is all a normal pass
    # pays; the refresh runs only when a bar lands or a close is revised inside the window.
    ("etf_book_live_track",
     ["python", "scripts/etf_book_live_track.py", "check"],
     ["python", "scripts/etf_book_live_track.py", "run"]),
    # r1587: the ticket embeds its own percentile block and `premium_percentile`'s
    # ticket-check demands it be the face THIS session published -- but the percentile face
    # only had a `check` leg ~1000 legs later, so every first cycle after `etf_premium`
    # grew premium_history.csv the ticket read yesterday's face and the leg went red with
    # "stale ticket" + four percentile mismatches (2026-11-12: ticket 11-11 vs face 11-12).
    # Writer before reader, same class as r1561/r1585. `run` is a 22s local NAV re-pull in
    # its own round; here it is the cheap face rebuild off the CSV already on disk.
    ("premium_percentile_write",
     ["python", "scripts/etf_book_premium_percentile.py", "--no-fetch", "run"]),
    # r1651: the two documents below print the live-width ruler's paired gap and its rung
    # disagreement, and E271 asks each of them for the number the face on disk carries. That
    # face's composer sat 300 legs LATER (next to its atlas inputs), so every pass that
    # repriced a width left the sheets quoting the previous generation and E271 went red on a
    # defect the reader could hold (2026-11-14: sheets printed +0.14pp, the face said +0.15pp;
    # 10 phases up vs 11). The composer reads the atlas payload's authoritative cells, never
    # the order document, so it has no cycle with the sheets -- writer before reader, the
    # r1587/r1561/r1585 class. Composition only (0.1s, engine-free); the heavy arm rebuilds
    # stay where they are, and the later leg keeps its check so a mid-pass reprice still shows.
    ("etf_book_live_widths_pre",
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--live-widths-check"],
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--live-widths"]),
    ("etf_book_order", ["python", "scripts/etf_book_order.py", "run"]),
    # r2085: the return-regime leg above runs BEFORE the ticket because the ticket quotes
    # its split, so the face it writes records the PREVIOUS bar's ticket and its identity
    # block then says NOT_EVALUATED for the rest of the day (two bars under one face -- the
    # r1642/r1781 class, which was reddening the smoke leg that reads it). This second leg
    # asks only that question, after the ticket has repriced: the probe re-reads the ticket
    # pointer and the panel tail (no repricing, ~0.2s) and says STALE when the pointer moved
    # or the panel advanced, so the ~50s re-derive is paid once and the face ends the run
    # naming the ticket that now exists.
    ("etf_book_return_regime_identity",
     ["python", "scripts/etf_book_return_regime.py", "check"],
     ["python", "scripts/etf_book_return_regime.py", "run"]),
    # r1283: the face above publishes ONE bar twice -- the pre-trade book marked at this
    # bar's closes (accrual.last) and the post-trade book at the same closes (ledger_row) --
    # and they disagree on k by 0.004658 (2026-11-10: 0.397063 vs 0.392405, CNY 4,693 of
    # notional). The ticket reads the first and prints it under the words "executed account".
    # This leg re-derives both totals from lots x price x 100, names which k the sheet
    # consumed, and publishes the answer on bm-a's own face. Verification only, writes no
    # book, offline, ~0s.
    ("etf_book_base_basis_audit",
     ["python", "scripts/etf_book_base_basis_audit.py", "run"]),
    # r1521: the executable section is embedded by etf_book_order AND published as its
    # own face -- same subtraction, two files, and until now only the ticket leg re-ran.
    # r1521 also changed WHICH book it subtracts (the sheet's own post-swap book, not the
    # entry sheet), so the stored face from before that change would otherwise sit there
    # quoting a 313,763 CNY round trip the page no longer orders. ~0.3s, offline.
    # r1585: this leg was CHECK-ONLY -- nobody wrote the face, so it was green for exactly
    # as long as the previous bar's ticket happened to be newest, and every new bar turned
    # it red with "two bars cannot be subtracted" while the operator's page lost its trade
    # table. It now WRITES on the newest ticket (the statement on that ticket's own bar,
    # disclosed), and the check leg right after it re-derives what was just published.
    ("etf_book_exec_delta", ["python", "scripts/etf_book_exec_delta.py", "run"]),
    ("etf_book_exec_delta_check", ["python", "scripts/etf_book_exec_delta.py", "check"]),
    # r2372: the live book's first month was only ever read by hand -- the ticket it holds and
    # the ledger it accrues had no leg saying what the account actually earned net of the
    # 10bp/edge it paid and the 511880 cash it parks. The face re-derives both arms from the
    # ledger's own actions (no re-price, ~1.2s, offline) and prints the verdict its own sample
    # size allows (TOO_SHORT_TO_JUDGE at 17 windows). It sits behind etf_book_order so it prices
    # the ticket that exists; check compares the recorded ledger byte stamp and each arm to
    # 1e-6, so a fresh face costs ~1.2s and only a moved ledger pays the rebuild (r1935: a leg
    # that cannot say STALE is a leg that re-runs unconditionally).
    ("etf_book_live_net_track",
     ["python", "scripts/etf_book_live_net_track.py", "--check"],
     ["python", "scripts/etf_book_live_net_track.py"]),
    # r1333: the ticket above is a 5-name beta-overlay book while the card and the ledger
    # run 12 names at an 8% vol target -- two published books with one operator. This leg
    # issues the ticket FOR the card's own config (names, weights and scale read off the
    # card, nothing re-ranked), so the operator's sheet cannot drift into the other book.
    # ~1s, offline, idempotent.
    ("etf_book_order_card", ["python", "scripts/etf_book_order.py", "card"]),
    # r2766: the CEO page's "how do I actually place this order" line quotes the fill-window
    # pair (price r2731 / beta decomposition r2733). Neither face had a leg here, so both
    # only moved when somebody hand-ran them; on any day the ticket advanced first, the page
    # refused to print the line (E685: measured on another tape) and nothing healed it --
    # a published face with no writer on the chain is the r1471 shape. They ride after the
    # ticket so the clock they check against (the ticket's own `as_of`) is the new bar.
    # Price ~47s and beta ~59s; both are offline re-derives of the same panel.
    ("etf_book_fill_window_price",
     ["python", "scripts/etf_book_fill_window_price.py", "check"],
     ["python", "scripts/etf_book_fill_window_price.py", "run"]),
    ("etf_book_fill_window_beta",
     ["python", "scripts/etf_book_fill_window_beta.py", "check"],
     ["python", "scripts/etf_book_fill_window_beta.py", "run"]),
    # r1882: the lot floor (etf_book_ticket_floor) answers "can this account place the
    # sheet", and at the 2026-11-19 card that is 14,876 CNY. It does not answer what the
    # sheet COSTS there: a broker's CNY 5 minimum commission is charged per ticket, so
    # twelve ~1e3-CNY legs pay ~52bp of commission where the model charges 2.5bp. This
    # face prices the curve and reads the lot floor from the published face (it never
    # recomputes it); its check re-derives every bp from the CNY it was paid in and
    # re-derives the verdict, so a moved card makes it STALE rather than quietly current.
    # ~2s, offline, reads the card ticket only.
    ("entry_price_write",
     ["python", "scripts/etf_book_entry_price.py", "check"],
     ["python", "scripts/etf_book_entry_price.py", "run"]),
    # r1619: the ticket is not the only thing the desk reads off this book -- the SIZE it should
    # run at is a separate published face (`etf_book_size_rulers_decision.json`: three rulers,
    # the smallest size all of them defend, and the money already deployed). That face names the
    # ticket it prices (`TICKET-*.json`) and is read by etf_book_rebalance_permission, so it has
    # to be written right after the ticket exists -- but the chain only ever ran its `check`,
    # which re-derives the published table from itself. Nothing on the chain regenerated it: the
    # file on disk was hand-run yesterday, and the ticket's own sizing question would keep being
    # answered by a table priced against an older book. `Tools/chain_writer_audit.py` (this round)
    # names it as WRITER_MODE_EXISTS_NOT_ON_CHAIN. ~52s, offline, no judge, same engine as the
    # published arm (identity legs reproduce the ticket first).
    ("etf_book_size_rulers_write",
     ["python", "scripts/etf_book_size_rulers_decision.py", "run"]),
    # r1490: the sheet now says whether the ledger it quotes ever moved, and the rewrite
    # path ("a published bar whose own panel input changed") had only ever run on a fixture.
    # This leg re-runs it on the REAL ledger -- control first (must reproduce the published
    # row exactly, else it refuses), then the moved-input case: published nav kept on the
    # row, the one later row rescaled, chain re-checked with the rounding-aware gate.
    # Offline, ~0.4s, writes only results/etf_book_order/restatement_shadow.json.
    ("etf_book_restatement_shadow",
     ["python", "scripts/etf_book_restatement_shadow.py", "run"]),
    # r1398: the entry-friction face reads today's ticket and the session's spot board,
    # so it needs the ticket legs above it -- and it needs the DAILY gate rather than a
    # hand-run, because #97 (etf_premium_sentiment) will be built on this forward series.
    # The gate itself lives in the script (trading day + after 15:30 + once per session
    # + 30-min failure backoff), so a chain cycle that fires at 09:00, 12:00 and 22:00
    # writes exactly one snapshot per session and never files an intraday board as the
    # close. <1s when it no-ops; one spot-board pull when it fires.
    ("etf_premium", ["python", "scripts/etf_premium_face.py", "fetch"]),
    # r2781: the fallback board is fetched in 80-symbol batches; one silently failed on
    # 2026-12-08 and one on 12-09, and because the fetch universe was read from the
    # NEWEST snapshot, those 160 names could never be requested again (1,670 -> 1,509).
    # The code repair lives in etf_premium_sina (retry + union universe); this leg keeps
    # the receipt, so the next decay is visible the day it happens instead of through a
    # red smoke leg days later. Offline, ~2s; `check` re-derives the counts from the
    # same snapshot bytes and names STALE when the board moves under it.
    ("etf_premium_universe_audit_write",
     ["python", "scripts/etf_premium_universe_audit.py", "run", "--probe"]),
    # r1175: the book publishes an annual return and a drawdown, and never what a bad
    # open costs. Two legs answer that, and the ORDER matters: the contamination face
    # runs first because the shock face quotes it (one reader, E270) -- behind it, the
    # shock face would disclose yesterday's clean worst day beside today's raw one.
    # ~35s + ~21s on the warmed panel, no network, single writer each.
    ("etf_book_flip_contamination", ["python", "scripts/etf_book_flip_contamination.py", "run"]),
    ("etf_book_shock_day", ["python", "scripts/etf_book_shock_day.py", "run"]),
    # r1366: the carry split answers "how much of the quoted return is repo interest",
    # and it must be priced on the same bar as the ticket it explains. Hand-run only
    # until now -- r1366 found it frozen on 2026-10-29 (base cell 11.33%) while that
    # day's ticket already read 11.19%, i.e. the same orphan-face class as r1257
    # (wide panel), r1290 (card), r1291 (width face) and r1295 (capacity): a face
    # refreshed by hand reads as current to every reader that only checks existence.
    # r1367: this leg now sits AHEAD of etf_book_order (above) so the executable sheet
    # never quotes yesterday's split next to today's headline.
    # r1314: the card and the forward ledger are two independent records of ONE frozen
    # decision, and nothing compared them. Every leg above refreshes a face; this one asks
    # whether the paper book actually owns the book the card sells (names, weights, scale,
    # cash, decision bar), re-derives the ledger's nav from those same weights (1e-10 today,
    # so a trade the book never published would show), and prices the drift the frozen
    # decision has accumulated plus what undoing it costs at the next decision. Rides the
    # chain for the r1257/r1290/r1291/r1293/r1295 reason: a hand-run comparison is a
    # comparison nobody makes. ~15s on the warmed panel, no network.
    ("etf_book_card_track", ["python", "scripts/etf_book_card_track.py", "run"]),
    # r1402: the supply line judges berths STANDALONE (against 510300) and the money line is
    # the book, so "zoo #96 failed" and "the book should not listen to it" were two different
    # sentences with only the first one measured. This leg keeps the join live for the same
    # reason every other book face rides the chain: a hand-run comparison is a comparison
    # nobody makes. ~150s (book panel already warm, plus the A-share panel for the volume
    # axis), no network, publishes a verdict rather than a judgement.
    ("etf_book_volgate", ["python", "scripts/etf_book_volgate.py"]),
    # The width face prices the disagreement BETWEEN those two faces ("what does the
    # ticket's 5 names cost against the card's 12"), and it was hand-run only: r1291 found
    # it sitting on 2026-10-23 while both faces above had moved to 2026-10-26 -- third
    # instance of the orphan-face class after r1257 (wide panel) and r1290 (the card).
    # ~70s on the same panel the two legs above already warmed.
    ("etf_book_width_audit", ["python", "scripts/etf_book_width_audit.py", "run"]),
    # The capacity face answers the money question the NAV ladder cannot: at a given
    # participation cap, how much capital can this book hold and what does it earn per
    # year THERE. Hand-run until r1295 -- the same orphan-face class as r1257 (wide
    # panel), r1290 (card) and r1291 (width face) -- so it rides the chain behind the
    # panel those legs already warmed (~110s, no network, no judge).
    ("etf_book_capacity_rule", ["python", "scripts/etf_book_capacity_rule.py", "run"]),
    # r1850: the page's supply_capacity section quotes this receipt, and until now no leg
    # wrote it -- the section sat a bar behind carrying provenance=no_writer, which reads
    # as "nobody produces this" about a script that exists. Hand-run only since r1309.
    ("etf_book_capacity_floor_gap", ["python", "scripts/etf_book_capacity_floor_gap.py"]),
    # r1293: the register of every live book face. The legs above each refresh ONE
    # face; nothing listed them together, so a face could be added, go stale, or sit
    # outside the chain with no single place to notice (r1290 and r1291 were both that
    # class). Every row is derived from its own artefact, so it also catches a pointer
    # that still names a file which no longer exists. <1s, no network, no judge.
    # r1329: it runs LAST among the faces (see the tail of this list). Parked here it
    # read ceo_page and the staggered ledger from the PREVIOUS run, so the first chain
    # of every day published two rows a bar behind the rest with nothing red.
    # r1319: the faces above each answer "what does THIS vehicle earn". A capital
    # allocator does not hold a vehicle, it holds an account size -- and nobody had put
    # the book, the four-ETF basket and the futures sleeve on that axis. Pure reader of
    # the spanning / capacity / futures faces already refreshed above: it measures
    # nothing, so its only failure mode is a missing input, which it reports instead of
    # zeroing. <1s, no network, no judge.
    # r1322 bm-a: `capital_placement` below reads results/futures_sleeve_economics.json as
    # its futures vehicle, and that face had NO leg of its own -- so the allocator priced a
    # sleeve off whatever bar a session last happened to rebuild it on (this round: 11-16
    # while the futures panel was already 11-17). Writer before reader (r1781 order law).
    # 1s pure in-repo re-derive, no network: `--check` asks the PANEL's last bar, so a fresh
    # face costs nothing and only a stale one pays the rebuild.
    ("futures_sleeve_economics",
     ["python", "scripts/futures_sleeve_economics.py", "--check"],
     ["python", "scripts/futures_sleeve_economics.py"]),
    ("capital_placement", ["python", "scripts/capital_placement.py", "run"]),
    # r1320: capital_placement put the card's 9.62% next to the capacity ladder's 7.28%
    # and called the 2.34pp between them an unattributed "run diff". They are three
    # measured things: knobs (card -> executable ticket, +3.73pp), the universe the two
    # faces were priced on (-5.55pp) and impact (-0.52pp). Re-deriving the 12-cell grid
    # costs ~5 min (the panel build dominates), so the chain runs the ENGINE-FREE audit:
    # the face must stay internally consistent, and must go red the moment a source face
    # it reconciles is re-derived to a new headline. 0.1s, no network.
    ("etf_book_cagr_reconcile", ["python", "scripts/etf_book_cagr_reconcile.py", "--check"],
     ["python", "scripts/etf_book_cagr_reconcile.py"]),
    # r1323: the book is turnover-bound, so "does it trade on noise" is a money question.
    # Re-deriving the six buffer arms costs the panel build (~80s), so the chain runs the
    # engine-free gate: the control arm must still reproduce the published cell, turnover
    # must stay non-increasing in the buffer, the census arithmetic must hold, and the face
    # must go RED the moment the production card advances past the bar it was priced on.
    # 0.1s, no network.
    ("etf_book_hysteresis", ["python", "scripts/etf_book_hysteresis.py", "--check"],
     ["python", "scripts/etf_book_hysteresis.py", "run"]),
    # r1325: r1324's buffer arm carried its own refutation in a caveat -- "a single better
    # arm can be one decision sequence". The adoption face re-priced the same k=0.05 arm on
    # 5 books x 4 decision phases (60 engine runs, ~3 min), so the chain runs the ENGINE-FREE
    # gate: frozen criteria must be echoed unchanged, the cell grid must be complete, the
    # phase signature must still be a real calendar, and the published verdict must be the
    # one the rule produces from the summary. 0.1s, no network.
    ("etf_book_buffer_adoption", ["python", "scripts/etf_book_buffer_adoption.py", "--check"],
     ["python", "scripts/etf_book_buffer_adoption.py", "run"]),
    # r1347: r1325 path-tested ONE buffer arm (k=0.05) and rejected it, while the published
    # hysteresis face still carries four more arms priced on a single decision sequence. This
    # face re-prices the whole arm grid on 5 books x 4 phases (100 engine runs) and adds the
    # per-cell breakeven cost. Heavy, so the chain runs the gate only: frozen rule echoed,
    # grid complete, phases still distinct, every verdict recomputed, control reproducing the
    # card -- and "behind the card" is the third state the runner pays a refresh for (r1346).
    ("etf_book_hysteresis_paths", ["python", "scripts/etf_book_hysteresis_paths.py", "--check"],
     ["python", "scripts/etf_book_hysteresis_paths.py", "run"]),
    # r1347: a breakeven quoted in bp/side is not a decision anyone can make -- the book pays
    # the impact model, not a flat cost. This face inverts the published sqrt cost law to the
    # capital at which each cell's saving covers its loss, and compares that crossing to the
    # size where the p90 trade already hits 1% of ADV. Two published faces, no engine: the
    # chain runs the gate, and "behind the card" is paid by a refresh (r1346).
    ("etf_book_buffer_price_of_size",
     ["python", "scripts/etf_book_buffer_price_of_size.py", "--check"],
     ["python", "scripts/etf_book_buffer_price_of_size.py", "run"]),
    # r1195 (bm-a): the sleeve-gate face answered "no gate earns adoption" on ONE decision
    # grid, and its own numbers named the vol gate as the closest arm. A rule that only
    # improves on one phase of the grid has not been measured (E188), so this face re-prices
    # that gate on 5 grids x 3 placebo schedules. The first version of it dropped the panel
    # prefix, which does NOT move an engine grid anchored at `start`, and published fifteen
    # identical paths; the gate below therefore refuses phases that are not distinct grids,
    # and refuses a face whose verdicts do not recompute from its own rows. Engine-free.
    # r1242 (bm-a): the paths face below is paired with results/etf_book_sleeve_gate.json and
    # the operator page prints "cannot verify" whenever the two sit on different bars -- but
    # only the paths leg was on this chain, so the sleeve section degraded to "cannot verify"
    # every day the panel advanced (measured 2026-11-02: gate 2026-10-30 vs paths 2026-11-02,
    # two smoke legs red). Producer before consumer, and the gate's own check now reads the
    # panel's last bar: behind it = "stale" -> rc2 -> this refresh re-prices the three arms.
    ("etf_book_sleeve_gate", ["python", "scripts/etf_book_sleeve_gate.py", "check"],
     ["python", "scripts/etf_book_sleeve_gate.py", "run"]),
    ("etf_book_sleeve_paths", ["python", "scripts/etf_book_sleeve_paths.py", "--check"],
     ["python", "scripts/etf_book_sleeve_paths.py", "run"]),
    # r1196 (bm-a): the card calls the 8% vol target "a drawdown tool, not an edge" while the
    # slot census says 87.3% of decisions were de-levered -- nobody had measured whether that
    # de-levering TIMES anything or is simply a smaller book. This face holds the same names
    # on the same grid at the book's own average exposure and permutes the engine's own scale
    # series (20 placebo paths) as the control. Engine-free: every arm is the engine's state
    # machine with one number replaced, and the identity arm must reproduce the engine's nav.
    ("etf_book_exposure_timing", ["python", "scripts/etf_book_exposure_timing.py", "--check"],
     ["python", "scripts/etf_book_exposure_timing.py", "run"]),
    # r1249 (bm-a): the ladder face existed only as a hand-run artifact -- it was not in this
    # table at all, so nothing checked it and nothing could rebuild it, and it sat on the
    # 2026-10-30 panel while the book priced 2026-11-03 (the r1248 pointer-3 finding). The
    # stamp gate now lives inside every book face's --check; a leg that is not in the table
    # can still never fire it.
    ("etf_book_exposure_ladder", ["python", "scripts/etf_book_exposure_ladder.py", "--check"],
     ["python", "scripts/etf_book_exposure_ladder.py", "run"]),
    # r1209 (bm-a) / E325: the card's extra bar was priced at 1.14pp/yr, which leaves the
    # operator's question unanswered -- is that lost information, or an unachievable fill?
    # This face prices the same signal at the only two fills a real order can get (the closing
    # auction of the decision bar, and the next open) and re-prices the close with an
    # extra-cost grid standing in for auction impact. Engine-free gate: the verdict must
    # recompute from the rows and the card/causal arms must reproduce the look-ahead audit to
    # 1e-6 pp, so a face quoting a different book cannot pass as evidence.
    ("etf_book_fill_venue", ["python", "scripts/etf_book_fill_venue.py", "--check"],
     ["python", "scripts/etf_book_fill_venue.py", "run"]),
    # r1203 (bm-a) / E24: the window axis of the vol target was swept once and sold as
    # "LOAD-BEARING" -- but every cell was priced on the SAME 20-bar decision grid, which is
    # the r1325 single-phase champion trap one level up. This face re-prices the window
    # ladder on four phases and asserts the shipped window against the production card's own
    # metrics; the gate recomputes the verdict from the published rows and refuses a face
    # whose criteria echo has drifted. Engine-free (one engine call per cell at run time).
    ("etf_book_vol_window_phase", ["python", "scripts/etf_book_vol_window_phase.py", "--check"],
     ["python", "scripts/etf_book_vol_window_phase.py", "run"]),
    # r1212 (bm-a) / E328: the face above ends on "the champion sits on the EDGE of the grid,
    # pushing further is the next face's job". This is that face: the same question carried
    # one grid lower (5/10/15/20/25 alongside the old 30 and the shipped 60), with the
    # adoption rule imported from the previous face rather than retyped. It also measures
    # which arms actually run the overlay, from the engine's own per-decision diag, because
    # windows below its minimum estimation history do not test a shorter estimate -- they
    # test the overlay switched off, and three of them would otherwise count as three grid
    # points. Engine-free at gate time (verdict and position recompute from the rows).
    ("etf_book_vol_window_edge", ["python", "scripts/etf_book_vol_window_edge.py", "--check"],
     ["python", "scripts/etf_book_vol_window_edge.py", "run"]),
    # r1348: every published number is one point estimate on ONE ordering of 1,651 days, and
    # the face that publishes the distribution (block bootstrap of the book's own return
    # path) can be re-judged from its stored resample rows without re-running the 2000
    # draw. The chain runs the gate only; the engine-free recompute re-derives every
    # percentile and share, so a hand-edited p50 is contradicted by the rows.
    ("etf_book_nav_envelope", ["python", "scripts/etf_book_nav_envelope.py", "--check"],
     ["python", "scripts/etf_book_nav_envelope.py", "run"]),
    # r1204 (bm-a) / E322: every published headline is a CAGR over all bars, which is
    # identical whether the growth is spread evenly or carried by ten days. This face prices
    # the tail on the book's own bars (drop-best 1/5/10 against a seeded random-drop placebo,
    # best month out) and, because two faces now publish the same book, measures the sibling
    # path bar-for-bar instead of assuming it is the same. Engine-free recompute of the
    # verdict from the stored bar returns (--check), so a hand-edited sentence is contradicted.
    ("etf_book_tail_dependence", ["python", "scripts/etf_book_tail_dependence.py", "--check"],
     ["python", "scripts/etf_book_tail_dependence.py", "run"]),
    # r1349: the block length was the one free parameter the envelope had to admit, so three
    # arms (week 5 / quarter 60 / year 250) were run against it. The comparison face quotes
    # numbers read off each arm, so the chain re-derives every quoted number from that arm's
    # own rows rather than trusting the summary.
    ("etf_book_block_length", ["python", "scripts/etf_book_nav_envelope.py", "blocks", "--check"],
     ["python", "scripts/etf_book_nav_envelope.py", "blocks"]),
    # r1350/E253: the card calls the 8% overlay "a drawdown tool" and every number behind
    # that sentence is a median or one path. Both books are now bootstrapped on the SAME
    # draw per resample, so the overlay's effect on the worst 1% is a measurement, not an
    # inference from two published bands. Gate re-derives every quoted delta from the
    # paired rows on disk (no 2,000-draw re-run).
    ("etf_book_voltarget_tail", ["python", "scripts/etf_book_nav_envelope.py", "voltail", "--check"],
     ["python", "scripts/etf_book_nav_envelope.py", "voltail"]),
    # r1349 / E255: every percentile in the block ladder carries its own sampling error, so
    # "arm A is calmer than arm B by 0.3pp" can be a description of the draw count rather
    # than of the market. This leg re-derives each interval, each permutation p and each
    # verdict from the arms' own rows (~1s; it reads NOISE rows, never a 2,000-draw re-run).
    ("etf_book_quantile_floor", ["python", "scripts/etf_book_quantile_floor.py", "--check"],
     ["python", "scripts/etf_book_quantile_floor.py", "run"]),
    # r1350 / E257: the production config is a cell in a 3x3 (names x cadence) grid chosen by
    # comparing single-calendar numbers, and r1325 showed that one calendar is not a level.
    # The atlas burns every decision origin inside one rebalance cycle for all 12 cells (280
    # engine runs, multicore, ~2 min), so the chain runs the ENGINE-FREE gate: the frozen cell
    # grid and criteria are echoed, every per-cell scalar and the grid's spread/band are
    # rebuilt from the 280 raw rows, and the verdict is the one the rule produces -- an edited
    # median or an edited verdict is red. 0.9s, no network, no panel build.
    # r1631: the eleven arm faces are priced by separate 280-cell engine sweeps, and the two
    # gates below only re-derive their own numbers -- so after r1630 moved the five cost arms
    # onto 2026-11-12, baseline and the five buffer arms stayed on 2026-11-06 and both checks
    # stayed GREEN while the comparison between them said MIXED_WORLDS (a withheld cost-axis
    # verdict that no leg could lift: r1471, a reader leg green says nothing about a writer).
    # This leg asks the world question -- is every face priced on the bar etf_book_spanning
    # publishes? -- and pays a rebuild of ONLY the arms that are not, inside a budget the 900s
    # leg timeout can hold; whatever it cannot fit stays named and red for the next run.
    ("etf_book_atlas_family",
     ["python", "scripts/etf_book_atlas_arms_rebuild.py", "--check-world"],
     ["python", "scripts/etf_book_atlas_arms_rebuild.py", "refresh", "--budget=1100"]),
    # r1921: the check re-derives all 280 cells from the receipt's own rows, so a face
    # priced on 2026-11-06 re-derived perfectly while the panel ran on (r1322/r1850 class:
    # self-consistency is not freshness). The writer is behind a panel-clock gate -- 8.6s
    # when the panel has not moved, 15+ minutes when it has, which is why no round ever
    # owned it by hand and the chain carried only `--check`.
    ("etf_book_phase_atlas_write",
     ["python", "scripts/etf_book_phase_atlas.py", "refresh"]),
    ("etf_book_phase_atlas", ["python", "scripts/etf_book_phase_atlas.py", "--check"]),
    # r1351: the atlas measured ONE arm (the production toll). r1163 (bm-a) priced the three
    # stockable follow-ups as variants of the same grid -- buffer k=0.05, 5bp/side, 20bp/side --
    # and published the verdicts, but no leg anywhere read that face back: a published verdict
    # with nothing consuming it is the r1266 line ("a ruling that lives only in a receipt is
    # not a gate"). This leg re-derives the whole payload from the four arm faces and refuses a
    # face that disagrees with its own sources; "source moved" is stale (the chain pays the
    # refresh, which is one JSON re-read, not an engine), an edit that no source explains stays
    # red. 0.4s, no network, no engine.
    ("etf_book_phase_atlas_arms", ["python", "scripts/etf_book_phase_atlas_arms.py", "--check"],
     ["python", "scripts/etf_book_phase_atlas_arms.py", "run"]),
    # r1354: the arms face retires the buffer family on a DIRECTION ("inside the band at every
    # strength"). A direction is not a knapsack: this leg re-derives the floor face, which fits
    # the axis and answers in the knob's own units -- the k that would be needed for the ruler
    # to see it -- and refuses the face if the fit or the answer was edited. Engine-free, 0.1s.
    ("etf_book_buffer_floor",
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--floor-check"],
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--floor"]),
    # r1355: the floor answered with a k on ONE axis. This leg re-derives the width axis -- the
    # knob r1350 refused to quote -- and it tests the SIGNS of the rungs before it fits a slope,
    # because a line through a hill has a slope that means nothing. Engine-free, reads the
    # published baseline grid, 0.05s.
    ("etf_book_width_floor",
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--width-check"],
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--width"]),
    # r1355: the buffer floor extrapolates k=7.79 past its last arm. The pool harvested the row
    # stocked at k=0.30 (the midpoint of the widest fitted gap) during the same round, so this
    # leg re-derives the read-back: predicted vs observed, with the tolerance set to 3x the fit's
    # own largest in-sample residual. A fit that is never tested is a claim, not a fit. 0.05s.
    ("etf_book_buffer_readback",
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--readback-check"],
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--readback"]),
    # r1356: the ladder's rung was a difference of two medians, and the two faces an operator
    # actually holds (card 12 names, ticket 5 names) are two points on that same ladder. This leg
    # re-derives the paired comparison over one complete R20 cycle, the second engine's rung on
    # the same step, and the as-issued 2x2 -- then rebuilds the verdict from those numbers. A
    # face whose stored label no longer follows from its own deltas is red. Engine-free: it reads
    # three published faces (atlas rows, capacity rungs, the live ticket), 0.1s.
    ("etf_book_live_widths",
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--live-widths-check"],
     ["python", "scripts/etf_book_phase_atlas_arms.py", "--live-widths"]),
    # r1907: the two faces a reader holds are written at legs 80/109/113, the width-arm family
    # that licenses their width is rebuilt at 146-150 -- so every time the family's verdict
    # moves, the card and the sheet keep quoting the width without its lineage until the next
    # round re-runs them by hand. r1905's smoke record caught exactly that (ONE_WORLD on the
    # family, no ONE_WORLD on the card). This leg is the r1850 shape: it says STALE only when
    # the family face is newer than either reader face, and the refresh it declares re-emits
    # both writers (~110s paid only on a moved family, 0.1s otherwise).
    ("etf_book_reader_faces",
     ["python", "scripts/etf_book_reader_faces.py", "check"],
     ["python", "scripts/etf_book_reader_faces.py", "run"]),
    # r1352 / E261: the arms face publishes labels, and a label is only a measurement if it is
    # rare when the data has no effect. This leg re-simulates the labeler on those same 12 cells
    # with each delta replaced by zero-mean noise of that cell's own band: an effect-free panel
    # reads REJECT 96.5% of the time, so the published REJECTs (buffer k=0.05 and both cost arms)
    # carry almost nothing while the rare NOT-SEPARABLE branch is the informative one. Engine-free,
    # ~2s; the refresh is a re-simulation, not an engine run.
    ("etf_book_rule_null", ["python", "scripts/etf_book_rule_null.py", "--check"],
     ["python", "scripts/etf_book_rule_null.py", "run"]),
    # r1637: the null face says the label is cheap; it cannot say which arm it is cheap about.
    # This leg asks each arm's own cells -- count the signs, then flip them exactly (2^12 worlds)
    # and see whether the median/z survives. Engine-free, reads one JSON, ~0.2s.
    ("etf_book_arms_signflip", ["python", "scripts/etf_book_arms_signflip.py", "--check"],
     ["python", "scripts/etf_book_arms_signflip.py", "run"]),
    # r1361: every reader of the toll-bracketing arms so far consumed them one arm at a time,
    # and the arms leg reads them for the BAND. The complementary question -- the atlas judges
    # its 12-cell ordering against each cell's own phase band, so at what toll does the ordering
    # stop clearing its own noise? -- had never been read as a ladder. This leg re-derives the
    # whole read-back from the published arm faces: rung membership comes off each face's audit
    # block (a face that moves two knobs is refused, not averaged in), the crossing is
    # interpolated, and the verdict must follow from its own numbers. Engine-free, reads six
    # JSONs, 0.1s.
    ("etf_book_atlas_toll_ladder",
     ["python", "scripts/etf_book_atlas_toll_ladder.py", "--check"],
     ["python", "scripts/etf_book_atlas_toll_ladder.py", "run"]),
    # r1188 bm-a: every published number for this book is one CAGR, and nothing said which part
    # of the day earns it -- the overnight leg the old book keeps while the order is pending, the
    # session leg the new book earns after the fill, the quiet bars, or the toll. This leg walks
    # the SAME Forward state machine with four log buckets (identity to Forward is a selftest leg,
    # so the attribution cannot drift from the engine) and the chain only recounts the published
    # arithmetic: buckets must sum to the total, per-bar x bars must reproduce each bucket, and the
    # two headline sentences (plain carry minus fill-bar drag) must equal that total. Reads one
    # JSON, ~0.1s; the run costs a ~20s panel build.
    ("etf_book_leg_attribution",
     ["python", "scripts/etf_book_leg_attribution.py", "--check"],
     ["python", "scripts/etf_book_leg_attribution.py", "run"]),
    # r1362: E275's one sign-stable direction (wider = better) was measured inside one grid on
    # one panel. This leg re-asks it on the E198 18-name cross and rebuilds the verdict from the
    # stored arm summaries, so a hand-edited verdict or a rung that never traded is red. It also
    # carries the seeded random-score control that separates a width sign from a volatility sign.
    # Gate-only in the chain (--check reads 20KB); the run costs ~4 min of panel build.
    #
    # r1168 bm-a: the leg is REGISTERED BUT NOT RUNNABLE -- `scripts/etf_book_width_cross.py`
    # has never existed in any commit (git log --all --diff-filter=D finds nothing), so listing
    # it makes the shared chain name a producer nobody wrote and turns every machine's
    # "chain runner is the shared leg list" leg red on a missing script (measured here
    # 2026-10-30 20:2x: missing_scripts=['etf_book_width_cross']). A leg whose script is absent
    # is not a leg; it is a reminder. Uncomment the block below in the same commit that lands
    # the script (bm-c r1362 owner), and the reminder disappears with it.
    # ("etf_book_width_cross",
    #  ["python", "scripts/etf_book_width_cross.py", "--check"],
    #  ["python", "scripts/etf_book_width_cross.py", "run"]),
    # r1327: the 8% sizing overlay is recomputed only at a decision and from a trailing
    # window, so it is late in two ways at once and the headline cannot tell them apart.
    # Re-deriving the four vol_window arms costs the panel build (~3 min), so the chain runs
    # the gate: frozen criteria echoed, control arm still reproducing the published cell,
    # the lag block still carrying measured slots, and the verdict still the one the rule
    # produces. 0.1s + one rebuild, no network.
    ("etf_book_voltarget_lag", ["python", "scripts/etf_book_voltarget_lag.py", "--check"],
     ["python", "scripts/etf_book_voltarget_lag.py", "run"]),
    # r1328: r1327's four-window face printed +1.60pp/yr for the 20-bar estimator -- on ONE
    # decision calendar, which is exactly the reading r1325 showed is not a level. Re-pricing
    # 4 windows x 4 phases costs 16 engine runs (~5 min), so the chain runs the ENGINE-FREE
    # gate: frozen criteria echoed, the cell grid complete (every window in every phase), the
    # phase calendars still distinct, the control still reproducing the published cell, and
    # the published verdict still the one the rule produces from the summary.
    # 0.1s, no network.
    ("etf_book_voltarget_phase", ["python", "scripts/etf_book_voltarget_phase.py", "--check"],
     ["python", "scripts/etf_book_voltarget_phase.py", "run"]),
    # Fifth instance of the same class, one layer up: every face above is machine-shaped,
    # so the one thing a human can actually read about the only money-making structure we
    # have did not exist. docs/live_book/<date>.md is a pure mirror (order, money split,
    # forward nav, backtest band, next rebalance) with zero new judgement; single writer
    # = bm-a, other hosts print an honest no-op. <1s, no network.
    # r1198: the 10 bp per side that every published number rests on is itself a measured
    # quantity, and until this leg it had no scheduled producer -- the page would have
    # quoted a stale tape (or the assumption) with nobody noticing. Runs BEFORE the page,
    # which formats it (r1318 ordering law).
    ("etf_book_cost_tape", ["python", "scripts/etf_book_cost_tape.py", "--check"],
     ["python", "scripts/etf_book_cost_tape.py", "run"]),
    # r1213: the expectation table's three rows are priced on two periods, two class
    # universes and two fill orderings, under one column. This leg prices each dial one at
    # a time on the book the operator holds (its own identity arms reproduce 12.78 / 9.60 /
    # 18.35), so the page can say which ruler made each number. Runs BEFORE the page, which
    # quotes it (r1318 ordering law). ~50s.
    ("etf_book_band_ruler", ["python", "scripts/etf_book_band_ruler.py", "check"],
     ["python", "scripts/etf_book_band_ruler.py", "run"]),
    # r1216: the band ruler said "three rows, three rulers" in a bullet under the table,
    # while row 1 kept printing the ticket's own 683-bar return under a 全窗 header. This
    # leg re-derives both windows of the operator's own book from the ruler's cells and
    # relabels that row; it runs BEFORE the page, which quotes it (r1318 ordering law). ~2s.
    ("etf_book_window_label", ["python", "scripts/etf_book_window_label.py", "check"],
     ["python", "scripts/etf_book_window_label.py", "run"]),
    # r1249: the page can only be priced on the last CLOSED panel bar, and the panel moves
    # one day behind the exchange while sina's daily endpoint catches up. So every evening
    # between the close and the panel taking the bar, the operator's page says the book is
    # worth what it was yesterday. This leg reads one snapshot quote per held name, proves
    # each quote's own previous close equals the panel's last bar close, and reports the
    # weighted move of the held leg -- no forecast, no ledger write, no ticket change.
    # bm-a is the writer; other hosts print an honest no-op.
    # r1251: it MUST sit ahead of the page that quotes it -- it was placed one slot after,
    # so the page kept printing yesterday's silence for a full round (r1318 ordering law).
    ("etf_book_live_quote", ["python", "scripts/etf_book_live_quote.py"]),
    # r1605: the face the page quotes ("this order pays CNY X above the basket") had a
    # `check` leg and NO producer -- it was hand-run, so the page quoted whatever somebody
    # last typed and `check` stayed green because it re-derives from the same file (the
    # r1471/r1594 "a reader with no writer" class). Local, deterministic, sub-second.
    ("etf_book_premium_leak_write",
     ["python", "scripts/etf_book_premium_leak.py", "run"]),
    # r1804: the label test priced five legs and could not say whether its 0.30 pp line is
    # calibrated for the board or for those five -- nor which of the other 1,600 tickers a
    # reader may treat as the same thing. This leg runs the same ruler over every label,
    # re-derives each pair from the panels, refuses a group published as a clique when a
    # pair inside it was not accepted, and cross-checks the pairs it shares with sibling_gap
    # (1.1s run / check).
    # r1805: moved ahead of the page that now quotes it -- it sat ~500 legs later, so the
    # section would have printed the previous chain run's census on every build (r1318/r1781
    # ordering law: a leg that a reader face quotes must run before that face).
    ("label_census",
     ["python", "scripts/etf_label_census.py", "check"],
     ["python", "scripts/etf_label_census.py", "run"]),
    # r1806: the mirror question -- two tickers under DIFFERENT names that are one basket. Two
    # price gates (share of days apart, then the gap's walk with event days removed), families
    # clique-tested with the label census's own functions, calibration re-measured each run on
    # the board's adjudicated same-name pairs. It must run before the page that quotes it
    # (same ordering law as label_census above): ~6s run / check.
    ("alias_census",
     ["python", "scripts/etf_alias_census.py", "check"],
     ["python", "scripts/etf_alias_census.py", "run"]),
    # r1808: the follow-up question the two censuses do not answer -- of the wide gaps they
    # priced, how many has history handed back inside one rebalancing grid after four sides of
    # cost. Candidates are read from the two censuses above (same-basket only, deduped); steps
    # (splits) are removed from the path before any width is measured. Must run before the page
    # that quotes it (r1318/r1781 ordering law); ~20s run / check.
    ("harvest_census",
     ["python", "scripts/etf_swap_harvest_census.py", "check"],
     ["python", "scripts/etf_swap_harvest_census.py", "run"]),
    # r1811: every census statement above is a reading of ONE 250-session window. This leg
    # re-asks the same two gates of the same pairs on the four years before it, so a reader can
    # see whether the verdict is a property of the pair or of the window. Gates are imported
    # from alias_census, so it must run after it and before the page that quotes it
    # (r1318/r1781 ordering law); ~4s run / check.
    ("alias_stability",
     ["python", "scripts/etf_alias_stability.py", "check"],
     ["python", "scripts/etf_alias_stability.py", "run"]),
    # r1814: K1 is a yes/no on a ruler that, on 2026-11-17, misses its own line by 0.87%.
    # This leg backs the line out into a capital figure and re-measures the same trade
    # against 60 sessions' own ADV, so the page can say how far from flipping it is.
    # Reads the year-gate face published above, so it must stay after it.
    ("capacity_edge",
     ["python", "scripts/etf_book_capacity_edge.py", "check"],
     ["python", "scripts/etf_book_capacity_edge.py", "run"]),
    # r2453: three faces were publishing round after round with NO leg of their own (r1282
    # orphan class: a face nothing re-derives freezes at whatever bar it was built on, and
    # every reader keeps quoting it as today's reading). All three sit after the faces they
    # read -- YEAR-GATE above, and capital_marginal_road / capacity_edge immediately above --
    # and all three are check/run pairs so the expensive half is paid only on real drift.
    #
    #  * month_concentration -- "10.2%/yr" is a property of one six-year path; this face
    #    re-compounds the shipped arm's own daily returns with the best k months zeroed, so a
    #    reader can see whether the money is spread over the calendar or arrives in three
    #    months. Its check is arithmetic on the published rows (identity gap, frozen criteria
    #    echo, verdict re-derive), ~0s; the run re-walks the panel and is paid only when it moved.
    ("etf_book_month_concentration",
     ["python", "scripts/etf_book_month_concentration.py", "--check"],
     ["python", "scripts/etf_book_month_concentration.py", "run"]),
    #  * year_boundary -- the only live blocker on the only profitable book misses its line by
    #    0.71pp (Y4 top-2 share 0.707 vs 0.700), so the question is whether that is the book or
    #    where 1 January falls. Reads YEAR-GATE, imports candidate_year_gate's ruler.
    ("etf_book_year_boundary",
     ["python", "scripts/etf_book_year_boundary.py", "--check"],
     ["python", "scripts/etf_book_year_boundary.py", "run"]),
    #  * capacity_caveat_drift_audit -- capital_marginal_road's caveat printed two numbers that
    #    contradicted that face's own capacity block; this audit recomputes the disputed one
    #    from the raw panel so the repair is evidence rather than opinion. Its check compares
    #    the two upstream inputs (capacity face cutoff/window/picks and the parsed caveat
    #    sentences) and re-derives the verdict from the published rows -- STALE when an input
    #    moved, CHECK FAILED when the file disagrees with itself (r1934 word discipline). The
    #    rebuild walks the whole ETF panel (>5 min measured on bm-c), hence check/run.
    ("capacity_caveat_drift_audit",
     ["python", "scripts/capacity_caveat_drift_audit.py", "--check"],
     ["python", "scripts/capacity_caveat_drift_audit.py", "run"]),
    # r1816: the gate prices three capitals (best / typical / worst session) and the ticket
    # is signed at the sheet's own 1,000,000. This leg feeds those three through the ticket
    # floor's resolver, so the page can say whether the same twelve names still place on a
    # typical day. It reads the capacity face published immediately above, so it stays after
    # it; the CEO page moved below both so it reads this run's numbers, not last run's.
    ("capacity_ticket",
     ["python", "scripts/etf_book_capacity_ticket.py", "check"],
     ["python", "scripts/etf_book_capacity_ticket.py", "run"]),
    # r1818: the gate says the signed 1,000,000 breaches the 1% ADV line on 0/60 sessions,
    # the ticket floor says the same capital cuts into whole lots. The two faces each print
    # true and a reader takes whichever they landed on; this leg folds both onto the signed
    # capital and publishes which line holds, the yuan overage, and the largest size at which
    # both hold. Reads the two faces published above, so it stays after both.
    ("ticket_band",
     ["python", "scripts/etf_book_ticket_band.py", "check"],
     ["python", "scripts/etf_book_ticket_band.py", "run"]),
    # r1934: the lot floor has had smoke legs since r1813 and NEVER a chain leg -- the face
    # was only ever re-derived by hand or by a red smoke leg, so every new bar froze it until
    # somebody noticed. capital_union_decision (below) reads it, which makes the freeze
    # invisible: the union page keeps printing yesterday's one-lot threshold as today's truth.
    # Cheap (reads the ticket already written at the top of this chain, ~0s, no network).
    # r1935: this leg was an unconditional `run` (~51s: it re-walks the whole panel for the
    # path block) because nothing cheap could tell a moved bar from a settled one -- the
    # face's own check only re-derived its own legs, so it was green no matter which day the
    # ticket named (r1850 class). etf_book_ticket_floor.check now compares against the newest
    # ticket and says STALE, so the leg becomes a check/run pair: ~1s on a settled face, and
    # the 51s rebuild is paid only when the ticket really moved.
    ("ticket_floor_write",
     ["python", "scripts/etf_book_ticket_floor.py", "check"],
     ["python", "scripts/etf_book_ticket_floor.py", "run"]),
    # r1934: two faces published straight to results/ with no chain leg and no smoke leg --
    # the r1282 orphan class, caught before it cost a stale number. sell_plan prices the OTHER
    # half of the ticket (the ticket only says what k must do to BUY another lot; this says
    # what a fall in k sells and what it costs) off the ticket above. capital_union folds the
    # carry book's first funding rung, the ETF book's capacity line and its one-lot floor onto
    # one page so "which book can this account open" has one answer instead of three. Both are
    # offline, ~1-2s, and both must precede daily_report/ceo_live_usage (r1318/r1781 ordering).
    ("etf_book_sell_plan",
     ["python", "scripts/etf_book_sell_plan.py", "check"],
     ["python", "scripts/etf_book_sell_plan.py", "run"]),
    ("capital_union_decision",
     ["python", "scripts/capital_union_decision.py", "--check"],
     ["python", "scripts/capital_union_decision.py"]),
    # r1320: the width family (fit -> return -> neighbors) was built by three consecutive
    # sessions and published straight to results/, so the page quoted a verdict that no leg
    # re-derived. That is the r1282 orphan-face class: the reader sees a number forever and
    # nothing notices when the panel it was measured on moves. They run in dependency order
    # and BEFORE the page, which prints all three (r1318/r1781 ordering law). The pair form
    # means check gates each refresh, so a fresh face costs no compute.
    ("etf_book_width_fit",
     ["python", "scripts/etf_book_width_fit.py", "check"],
     ["python", "scripts/etf_book_width_fit.py", "run"]),
    ("etf_book_width_return",
     ["python", "scripts/etf_book_width_return.py", "check"],
     ["python", "scripts/etf_book_width_return.py", "run"]),
    ("etf_book_width_neighbors",
     ["python", "scripts/etf_book_width_neighbors.py", "check"],
     ["python", "scripts/etf_book_width_neighbors.py", "run"]),
    # r1873: four axes, one sentence. `--check` re-derives the verdict AND the sentence from
    # the faces it quotes and prints STALE FACE_BEHIND the moment any upstream axis moves --
    # that word is what makes this leg a writer instead of a permanently-red summary (r1850).
    ("etf_book_closed_axes",
     ["python", "scripts/etf_book_closed_axes.py", "--check"],
     ["python", "scripts/etf_book_closed_axes.py", "run"]),
    # r2122: the k-gap section (how many whole lots the sheet could not buy, and which name
    # is cheapest to top up) had no writer on this chain at all -- `etf_book_k_gap.py`
    # existed and published a bar, and nothing re-ran it, so the section sat five sessions
    # behind the order sheet while the page printed its numbers beside today's (r1282/r1322
    # class: a face a human last ran).  It sits BEFORE the page leg because the page prints
    # this section: a writer after its reader is one pass behind every round (r1781).
    # The script re-derives from the ticket in ~1s. r2847: it used to have no separate
    # check mode, so "check" here was the writer itself -- a leg that can only answer by
    # rewriting, which is exactly the shape the word audit calls a candidate (it can never
    # say the face is behind).  It now has a real check: a moved ticket prints STALE (the
    # chain pays the ~1s rebuild), same bar with different numbers prints CHECK_FAIL and
    # stays red (r1934's two-sided rule), and a missing face prints the "face missing" word
    # the chain repairs on (r1581).
    ("etf_book_k_gap",
     ["python", "scripts/etf_book_k_gap.py", "check"],
     ["python", "scripts/etf_book_k_gap.py"]),
    # r2777: k_gap prices ONE sheet; the operator's three questions (which ruler pressed the
    # difference, what it is worth a year in the book's own return, and whether it is a
    # caliber or a day-to-day accident) need the series. It reads the same tickets and sits
    # immediately after its producer, so one chain run keeps the panel on the order sheet's
    # own bar. check re-derives every published number from the tickets: a moved ticket
    # prints STALE (the chain pays the ~0.3s refresh), a tampered number prints CHECK
    # FAILED (r1934: the two must not share a word).
    ("etf_book_k_rule_gap_series",
     ["python", "scripts/etf_book_k_rule_gap_series.py", "check"],
     ["python", "scripts/etf_book_k_rule_gap_series.py", "run"]),
    # r2444: the cohort-age face (r2443: is the 11.5% carried by young listings?) was
    # published once by a human round and had no writer here -- the same r1282/r1322 class,
    # one generation away from being a permanent orphan. Wiring it in exposed the second
    # half of r1850: its `check` only re-read its own JSON, so it could never say "I am
    # behind the panel" and run_leg would never pay the refresh. The face now stamps
    # `panel.last_bar` and `check` asks the daily panel directory (fixed 24-name probe,
    # ~0.1s) -- drift prints STALE, an unreadable panel prints UNMEASURABLE and claims
    # nothing. The run is a full six-arm walk (~2min), so this leg sits late, after the
    # cheap ETF-book faces.
    ("etf_book_cohort_age",
     ["python", "scripts/etf_book_cohort_age.py", "check"],
     ["python", "scripts/etf_book_cohort_age.py", "run"]),
    # r2445: the other half of the "this panel is only survivors" worry. cohort_age asks
    # whether the money sits in names that were young when bought; this asks whether it
    # needs names that did not exist yet at all (1350 of 1542 names first print after
    # 2020-01-01) and whether a handful of names carry it. Four arms, ~75s, same engine
    # and same panel probe as cohort_age -- drift prints STALE, an unreadable panel prints
    # UNMEASURABLE and claims nothing. Sits immediately after cohort_age because both write
    # a table a reader compares side by side.
    ("etf_book_universe_birth",
     ["python", "scripts/etf_book_universe_birth.py", "check"],
     ["python", "scripts/etf_book_universe_birth.py", "run"]),
    # r2441: the page's roster section (r1725) quotes results/lane_roster_disk_audit.json,
    # and no leg ever re-ran that audit -- so on 2026-12-04 the section was priced 2026-12-02
    # against a 12-03 page and live_book_section_bars called it `no_writer`, which the smoke
    # leg reads as red ("behind the page and no chain leg re-runs it", r1322). The audit is
    # disk-only (~2s, no network, no engine) and its cutoff is the newest bar of the panels it
    # scans, so re-running it is exactly what keeps the section on the page's own day. It sits
    # BEFORE the page leg because the page prints this section (r1781: writer before reader).
    # r2499: this copy exists only for the ORDER, so it needs its own name. The resumable
    # runner keys `done` by leg NAME, so a second entry wearing the first one's name
    # finished (and counted toward "473/473") without ever executing -- the r2441 promise
    # ("re-run the roster audit right before the page that quotes it") was unreachable in
    # the only mode this machine runs. Two legs may never share a name; selftest leg
    # "every leg name is unique" fails if one is added again.
    ("lane_roster_disk_audit_pre_page",
     ["python", "scripts/lane_roster_disk_audit.py", "run"]),
    ("etf_book_ceo_page", ["python", "scripts/etf_book_ceo_page.py", "run"]),
    # r2903 (r2901/r2902 red): the three independent money rulers sit at legs 19-21
    # because the capacity gate / ceiling faces read the census, but they read the newest
    # LIVE-BOOK-*.json the page above writes. On a new-bar pass their early copies price
    # the previous bar while the ticket and page move on, and the witness at the tail
    # goes red SIGNED_MONEY_FIELD_UNWITNESSED (had to be healed by hand with --only).
    # This leg sits right after the live-book writer (producer before consumer) and
    # re-checks each ruler through the chain's own stale-pays contract, so a moved bar
    # refreshes them before the witness reads them. A same-bar drift stays red.
    ("etf_book_rulers_after_livebook",
     ["python", "Tools/etf_book_rulers_after_livebook.py"]),
    # r1834: the overnight-diff face priced the two most recent day pages, and the page above
    # is one of them -- but it had no producer here, so every chain run that regenerated the
    # page left the face pricing yesterday's bytes. The smoke leg then printed a dozen
    # `counts.*` mismatches, which read as a broken face rather than a stale one (r1282 class:
    # a face a human last ran). The pair is ordered: write, then check. The check now names a
    # moved page as STALE, which is the word that lets the chain pay the refresh below it.
    ("etf_book_day_delta_write", ["python", "scripts/etf_book_day_delta.py", "run"]),
    ("etf_book_day_delta",
     ["python", "scripts/etf_book_day_delta.py", "--check"],
     ["python", "scripts/etf_book_day_delta.py", "run"]),
    # r1639: r1638 found one sentence copied twice onto this page (the two copies read as
    # two independent pieces of evidence) and the block-level leg could not see it, because
    # `"..." in _md` is immune to repetition. That instance is fixed; this leg is the class:
    # it reads the PUBLISHED bytes of every CEO-facing face and refuses a prose sentence
    # carrying a number that appears twice. ~1s, no network, no judge; a face with almost no
    # prose is named as "too little prose to judge" instead of reading clean.
    ("page_repeat_guard", ["python", "Tools/page_repeat_guard.py", "scan"]),
    # r1150: the four-tier ticket menu is the same book sold at four betas, and it
    # lived a full round with no scheduled producer -- the r1290 two-face class. bm-a
    # is the writer; other hosts print an honest no-op. ~2s warm / ~30s on a new bar.
    # r2539: it was a bare `run`, so the r2536 failure read GREEN -- for eighteen days the
    # writer guard refused, `run` returned rc0 having written nothing, and the leg had no way
    # to say "the ticket is behind the panel". check is ~0.05s and prints STALE (rc2, the word
    # this arm pays on) when the face's bar lags the live panel or no face is on disk; it stays
    # silent on a host that may not write, so a live owner cannot start a paid loop its own
    # no-op cannot fix (r1850).
    ("etf_book_beta_menu",
     ["python", "scripts/etf_book_beta_menu.py", "check"],
     ["python", "scripts/etf_book_beta_menu.py"]),
    # r2543: the ticket's "what each tier actually landed on" column reads this face, and the
    # face had no leg at all -- a page that quotes a producer nobody refreshes is the r2475
    # shape ("a red that can never say STALE"). It also had no basis gate: it measured on the
    # raw panel while the ticket sizes on the repaired one, printing 0.4-1.8pp too much
    # delivered beta on every tier. check is ~0.1s and answers both (bar vs panel, and basis
    # vs etf_book_order.REPAIR_PANEL) in the chain's own STALE word; run re-measures (~90s).
    ("etf_book_beta_estimator_hitrate",
     ["python", "scripts/etf_book_beta_estimator_hitrate.py", "check"],
     ["python", "scripts/etf_book_beta_estimator_hitrate.py", "run"]),
    # r2540: r2537 measured what beta was delivered, r2538 whether the permission policy
    # caused the shortfall, r2539 printed both on the ticket -- all three assumed the tier
    # ladder is walkable at all. It is not. The sizing rule clips k at 1.0, so the 0.50 tier
    # is unorderable on 41% of grid points, and raising the ceiling is not a way out (59% of
    # points still fall short at 1.50x). check is ~0.05s and prints STALE (rc2) when the
    # face's bar lags the panel; run re-prices the table (~20s on a new bar).
    ("etf_book_beta_reachability",
     ["python", "scripts/etf_book_beta_reachability.py", "check"],
     ["python", "scripts/etf_book_beta_reachability.py", "run"]),
    # r2546: every face above reads the book as one return series and regresses it. r2545 put two
    # of them on one panel basis and they agreed -- an agreement between two readings of the same
    # ruler is not a cross-check. This leg asks the twelve names the order sheet actually holds
    # for their own betas and weights them; the only window it splits from the regression ruler is
    # roll756 (17.1pp), which is ~3 years of re-decisions, i.e. names that are not today's names.
    # check is ~0.4s (receipt-only, prints STALE rc3 when the roster or panel digest moved); run
    # re-prices 13 series, ~3s.
    ("etf_book_beta_holding_ruler",
     ["python", "scripts/etf_book_beta_holding_ruler.py", "check"],
     ["python", "scripts/etf_book_beta_holding_ruler.py", "run"]),
    ("etf_book_width_null_production", ["python", "scripts/etf_book_width_null_production.py"]),
    # r1646: the null face above answers "is the width sign the panel's or the score's", and the
    # reader was left with no way to tell "no width effect" from "this ruler cannot see one".
    # The positive control prices a perfect-foresight score (and its negation) so the sign MUST
    # appear, then fades it with Gaussian noise to find the smallest gap still read. 67.5s
    # measured on the 2026-11-13 panel -- default budget covers it, no override needed.
    ("etf_book_width_positive_control", ["python", "scripts/etf_book_width_positive_control.py"]),
    # Fourth instance of the orphan-face class, and the worst-placed one: the staggered
    # 5+5 book is the config this firm calls its production book, but its accrual ran only
    # off a scheduled task that no longer exists on this host (schtasks: not found), so the
    # ledger sat at 2026-10-23 while the panel had already printed 2026-10-26 -- a stale
    # track record on the face with the best measured numbers (Sharpe 1.32). The ledger is
    # idempotent per signal date (re-running a date replaces that row), so riding the chain
    # cannot double-count a bar; the scheduled task, if it ever returns, is harmless too.
    ("etf_paper_signal", ["python", "scripts/etf_paper_signal.py"]),
    # r1449: three rulers (denominator / window / universe) each priced on their own face,
    # and the cell they never shared -- graded universe x the common window -- is the one
    # that lands lowest (k 0.3931 vs the 0.4603 in force). This leg re-derives the desk
    # sentence from the receipt's own cells and the newest ticket (0.1s, no panel): a stale
    # receipt after a new ticket lands raises rc1 and the round re-runs the 73s table.
    ("etf_book_size_rulers", ["python", "scripts/etf_book_size_rulers_decision.py", "check"]),
    # r1450: the rulers table answers "how wide is the argument"; the desk has to answer
    # "may the weight in force stay" before the 2026-11-11 rebalance. This leg re-derives
    # the permission from the same receipt: circular (the ticket's own construction),
    # path (measured on decision bars) and static (a mix, not a path) readings are told
    # apart, and keeping the size is allowed only if a PATH reading reaches the money.
    # Live: every path reading is below the money, the only reading above it is the static
    # denominator mix -> size at k=0.393073 (CNY 392,616), a cut of CNY 67,180. `check`
    # form (0.1s, published JSON only) so a drifted receipt or a newer ticket turns red
    # instead of leaving a stale permission on disk (r1290 class).
    # r1559: this leg checked the receipt and nothing rebuilt it, so on a busy bar the
    # permission on disk was whatever the last human round left behind and the check could
    # only ever read drift (r1282 class: a check with no producer). `run` is a 0.3s reprice
    # from published JSON -- write it immediately before checking it.
    ("rebalance_permission_write",
     ["python", "scripts/etf_book_rebalance_permission.py", "run"]),
    ("rebalance_permission",
     ["python", "scripts/etf_book_rebalance_permission.py", "check"]),
    # r1856: this receipt is the gap face's input (its only file input is the permission
    # JSON), yet the write leg sat eight legs BELOW cut_order_gap, so any standalone
    # refresh of the permission left the gap face priced against an older receipt and its
    # own check went red with "the permission receipt was rewritten after this face was
    # priced" -- a red the chain could not clear except by re-running the writer by hand
    # (2026-11-20 00:54 receipt vs 11-19 18:14 face). Dependency order is the chain's whole
    # contract, so the pair moves up to sit immediately after the permission it certifies.
    # Content-gated (same permission numbers + same panel cutoff = no-op 1s; rebuild 44s).
    ("cut_gate_pass_write", ["python", "scripts/etf_book_cut_gate_pass.py", "run"]),
    ("cut_gate_pass", ["python", "scripts/etf_book_cut_gate_pass.py", "--check"]),
    # r1451: the permission says what the desk MAY hold; it says nothing about what the desk
    # will ORDER. The order path derives its own k from an expanding beta and reads no
    # permission, so this leg measures the gap between the two published surfaces and scans
    # the source tree for a consumer of the permission's numbers. Live: order 0.460253 vs
    # permission 0.393073 (CNY 67,180 over), zero readers -> the cut is refused on paper and
    # nothing trims it; the trim block prints the per-leg lots so obeying it is mechanical.
    # `check` form (0.1s, published JSON + source scan, no panel).
    # r1559: same defect as the leg above, and it had a cost this afternoon -- the table was
    # rebuilt at 17:26, the permission it prices against at 17:43, so the page printed "two
    # receipts disagree" all afternoon and refused to certify a book that was 3.91pp under
    # its own limit. `run` (2s, published JSON + the ticket's own prices) now sits directly
    # ahead of the check, in dependency order: permission -> gap.
    ("cut_order_gap_write", ["python", "scripts/etf_book_cut_order_gap.py", "run"]),
    ("cut_order_gap", ["python", "scripts/etf_book_cut_order_gap.py", "check"]),
    # r1824: the cash ladder priced six tenor policies over the whole history, but its ticket
    # is stamped with ITS cutoff ("roll GC001 on the first bar at/after 2026-10-27"), so the
    # reader of the CEO page got "the sleeve earns CNY 5,295/yr at the 1-day rate" and no
    # answer to "which tenor do I buy this morning". This face answers that one question off
    # three files (permission face for the cash and the decision date, repo panel for quotes)
    # and adds the constraint the ladder face did not carry: the cash must be back by the
    # decision bar, so a tenor whose maturity lands past 2026-12-09 is excluded with its own
    # number instead of ranked. Reads cut_order_gap above, so it stays after it (0.1s).
    ("cash_roll_today",
     ["python", "scripts/etf_book_cash_roll_today.py", "--check"],
     ["python", "scripts/etf_book_cash_roll_today.py"]),
    # r1829: every line on the executable sheet is priced at the decision bar's close and the
    # fill happens at the next open -- and the page's whole account of that distance was the
    # five words "open price will differ". This face measures it on the ticket's OWN five
    # names (overnight gap open_t/close_{t-1}-1, pooled, in bp and in CNY on the ticket's own
    # traded amount): median +0.0bp, the middle six tenths -30.4..+25.6bp = CNY 2,419 against
    # a CNY 691 double-sided fee. Without a producer the reader's band is whatever bar a human
    # last ran it on (r1282 class), so `run` (0.4s, ticket + five daily panels, no network)
    # writes it immediately before the check. A gap is a price level move, not a cost -- it
    # moves the exposure by the same percentage and is paid to nobody, so the block says on
    # the page that it cannot be added to the commission line.
    ("open_gap_write", ["python", "scripts/etf_book_open_gap.py", "run"]),
    ("open_gap", ["python", "scripts/etf_book_open_gap.py", "check"]),
    # r1830: the CEO page has quoted this face since r1827 ("this order is 0.3425% of its
    # own ADV -> fits, room for 2.92x more"), and the face still had no producer -- exactly
    # the r1282 class the open_gap legs above were added for, so the reading the reader saw
    # was whatever ticket a human happened to last run it on. `run` costs 44s (it rebuilds
    # the pooled panel; measured 43.6s on bm-c r1830) and its check now also refuses a face whose
    # ticket_stem is not the newest TICKET-* on disk, so the pair cannot drift silently.
    # r1832: 44s paid every round for inputs that move about once a trading day, so `run` is
    # now content-gated on inputs only -- ticket bytes + gate face bytes + collector status
    # bytes + a name/size/mtime census of data/daily + the script's own bytes. Same inputs
    # => prints SAME_INPUTS and touches nothing (0.2s measured on bm-c r1832 vs 38.0s for the
    # build); any of the five moving => INPUTS_CHANGED and the build runs. The key holds no
    # clock: a gate that fires on the wall clock is a gate that never fires.
    ("capacity_at_size_write", ["python", "scripts/etf_book_capacity_at_size.py", "run"]),
    ("capacity_at_size", ["python", "scripts/etf_book_capacity_at_size.py", "check"]),
    # r1453: cut_order_gap and cut_gate_pass answer two halves of the same 11-11 question --
    # what the desk must SELL, and whether obeying that sale moves the calendar gate. Neither
    # printed the other, so a desk had to hold two receipts at once. etf_book_decision_line
    # folds both plus the year gate into ONE row (size, trim in lots, the three prices of
    # obeying) and goes RED when the two receipts disagree on a shared number, so a hand-typed
    # figure cannot survive. `check` form re-derives from the same files (0.1s, no panel).
    # r1593: same producer-less defect as the leg below, and its cost was a CEO-facing
    # refusal -- all evening the decision line printed CONFLICT_BETWEEN_RECEIPTS and quoted
    # NO size, because this receipt still said decision_date 2026-11-11 (written 18:32 the
    # day before) while the permission had moved to 2026-12-09. The check could not see it:
    # it re-derives the receipt from its own rows, so a stale receipt reads perfectly
    # consistent. `run` is content-gated (same permission numbers + same panel cutoff =
    # no-op 1s; it rebuilds in 44s only when an input actually moved).
    # (the cut_gate_pass pair moved above cut_order_gap at r1856: it is that face's input)
    # r1282: this face had a `check` and no producer. Its own selftest says it re-derives in
    # 0.1s from files already on disk, so on every new bar the published row was a bar behind
    # its own inputs and the check could only ever read drift -- a red nobody could clear
    # except by hand (r1290 class: a face with no scheduled producer is indistinguishable
    # from one that agrees). Write it immediately before checking it.
    ("decision_line_write", ["python", "scripts/etf_book_decision_line.py", "run"]),
    ("decision_line", ["python", "scripts/etf_book_decision_line.py", "--check"]),
    # r1454: the decision row sized the order but asked nothing about the object being
    # judged. The year gate has always judged the book BEFORE the execution wrapper; the
    # desk runs the book AFTER it. etf_book_wrapper_year_gate prices all three arms on
    # identical bars (plain / book+beta-overlay+repo-cash / the ticket's own untargeted
    # construction) and hands them to the same frozen gate. Live: plain CONDITIONAL,
    # wrapped CONDITIONAL (no check moves), ticket construction ADMIT at top2 0.6752 --
    # and that pass comes from owning less (k 0.23-0.47), which the face prints as
    # compression_note instead of a clean bill of health. `--check` re-derives published
    # JSON only (1.7s warm, no panel).
    # r1918: that same "published JSON only" is why the check could never notice its own
    # age -- every assertion re-derives from the receipt's rows, so a Friday verdict reads
    # consistent forever while the gate it answers to has already priced Monday. The probe
    # now asks the year gate's own `data.last` (one JSON read, no panel, ~1.6s), says STALE
    # in that one direction and FACE_AHEAD_OF_GATE in the other (rebuilding here would copy
    # the older panel over a newer reading). Refresh is paid only on STALE: ~52s.
    ("wrapper_year_gate",
     ["python", "scripts/etf_book_wrapper_year_gate.py", "--check"],
     ["python", "scripts/etf_book_wrapper_year_gate.py", "run"]),
    # r1493: the scale-floor face is judged BY that gate (it imports admission_block), so it
    # has to answer to it whenever the gate is rebuilt -- and nothing made it. On 2026-11-10
    # the smoke leg that compares the two read top-2 0.7108 here against 0.7067 there: this
    # file was written 11-08, the gate rebuilt 11-10, and both numbers were correct for their
    # own panel. Two published faces quoting one book at two concentrations is a reader
    # problem, and a note cannot fix it. `run` is a panel build (~1 min), so the leg is the
    # cheap identity re-check: the zero-floor arm must reproduce the adopted book's verdict
    # and top-2 share, and the face must not disagree with itself. rc3 = drifted, re-run the
    # face (which is the adoption-path measurement and stays off-chain by design).
    # r1850: the refresh is declared here now instead of being left to a human. The leg was
    # check-only, and its drift message never said STALE, so the chain's own repair rule
    # (pay the refresh only when the probe names itself stale) could never fire -- the face
    # sat at 2026-11-18 while the gate walked to 11-19 and the smoke leg that pins floor=0
    # against the adopted book went red instead. The probe now names its drift as stale and
    # the writer below is the ~1min panel build it was always asking a human to run.
    ("scale_floor", ["python", "scripts/etf_book_scale_floor.py", "check"],
     ["python", "scripts/etf_book_scale_floor.py"]),
    # r1456: every 11-11 face treats the trim as the end of the story, but k_schedule
    # re-derives k every 20 bars and carries no memory of it. This leg re-derives the
    # published lifetime face from the same panel (control arm first: the schedule's last
    # decision bar must reproduce the ticket k, or nothing is published). ~50s (panel).
    # r1640: the same shape r1639 fixed one leg earlier. This probe's ~53s arm rebuilds the
    # panel, so the day the panel gained a bar every number it publishes moved, it printed
    # "panel_last_bar A vs B" as one more CHECK_FAIL, and the chain had no refresh it was
    # allowed to pay -- the face sat red across records until a human re-ran `run`. Its
    # `check` now separates STALE (the panel moved forward) from DRIFT (the same bar no
    # longer reproduces), so the probe may pay this refresh on its own.
    ("permission_persistence",
     ["python", "scripts/etf_book_permission_persistence.py", "--check"],
     ["python", "scripts/etf_book_permission_persistence.py", "run"]),
    # r1457: r1456 proved a one-off trim can be erased by a single upward step, but nothing
    # stored the floor between decision bars -- each permit is regenerated from the current
    # ticket and the sheet reads it only when printing. This leg keeps an append-only ledger
    # of issued floors and re-derives, from published receipts only, whether the floor is
    # still in force on the PATH (HOLDING / REAPPLY_REQUIRED / NOT_ENFORCED / REISSUE_REQUIRED).
    # `check` re-derives 7 fields from the four input faces (0.1s, no panel).
    # r1639: the ledger had no refresh declared, so the day the ticket rolled over it went
    # red and stayed red until a human re-ran the builder by hand (11-12 face on an 11-13
    # ticket sat in two chain records). Its `check` now separates STALE (the ticket moved)
    # from DRIFT (an edit), so the probe may pay this refresh on its own.
    ("floor_ledger", ["python", "scripts/etf_book_floor_ledger.py", "check"],
     ["python", "scripts/etf_book_floor_ledger.py", "run"]),
    # r1459: the ledger says the floor must be re-applied on the next decision bar, which
    # reads like a second control (clip every bar). This leg prices both rules on the panel
    # and proves they are ONE path on this construction -- so the obligation is to trim at
    # each decision, not to add a continuous clamp -- while quoting what obedience costs
    # (pp/yr of exposure, and whether trading goes up or down). `check` re-derives the
    # identity gap, the obedience price and the verdict from the published arms (0.2s, no
    # panel; the `run` form is the 55s panel measurement and lives off-chain).
    # r1917: this receipt is the price of obeying the floor on TODAY's panel, and it was
    # 12.9 days old -- the check re-derives the identity gap from the receipt's own cells, so
    # it stayed green the whole time (r1594). `run` is 53s and writes the receipt the check
    # then grades.
    ("floor_toll_write", ["python", "scripts/etf_book_floor_toll.py", "run"]),
    ("floor_toll", ["python", "scripts/etf_book_floor_toll.py", "check"]),
    # r1329: the register summarises the faces, so it must be the LAST book leg. Until
    # this round it sat ~50 legs earlier, ahead of etf_book_ceo_page and etf_paper_signal,
    # and its rows for those two faces were therefore always one run old (as_of
    # 2026-10-27 against card/ticket/forward 2026-10-28, verdict still "ok" because a
    # stale row is not an error in its own schema). Every other face is written above, so
    # from here the register has nothing left to miss. <1s, no network, no judge.
    ("etf_book_registry", ["python", "scripts/etf_book_registry.py", "run"]),
    ("regime_thermo", ["python", "scripts/regime_thermo_build.py"]),
    ("regime_dualarm", ["python", "scripts/regime_gate_dualarm.py", "run"]),
    ("rev_osc_export", ["python", "scripts/rev_osc_signal_export.py", "run"]),
    ("minute_feed", ["python", "scripts/update_minute_feed.py"]),
    # r2117: the minute panel had a writer here and no reader anywhere -- product on disk
    # that nothing consumed (r1108 family). This leg is that reader: it audits what the
    # collector delivered, prices the 10:00-vs-open fill and sizes the intraday-reversal
    # question the block board still files as data-blocked. check() asks the CSVs, so a
    # panel that advances past the face says STALE and the refresh below is paid.
    ("minute_feed_first_reader",
     ["python", "scripts/minute_feed_first_reader.py", "--check"],
     ["python", "scripts/minute_feed_first_reader.py", "run"]),
    ("ths_panel", ["python", "scripts/update_ths_panel.py"]),
    ("ah_panel", ["python", "scripts/ah_panel_puller.py"]),
    ("fund_premium", ["python", "scripts/update_fund_premium.py", "snapshot"]),
    ("fundamental", ["python", "scripts/update_fundamental.py"]),
    ("b_layer", ["python", "-m", "firm.risk.b_layer_filter"]),
    ("fund_statements", ["python", "scripts/update_fund_statements.py"]),
    ("t24_paper", ["python", "scripts/t24_prospect_paper.py", "run"]),
    ("t24_promote", ["python", "scripts/t24_prospect_promotion.py", "run"]),
    ("aggr_paper", ["python", "scripts/aggressive_lab.py", "paper"]),
    ("alloc_paper", ["python", "scripts/alloc_paper.py", "run"]),
    ("grid_paper", ["python", "scripts/grid_paper.py", "run"]),
    ("system_v1", ["python", "scripts/system_v1_paper.py", "run"]),
    # r1681: that lane had a reader (r1129) and no producer. Its only scheduler
    # lives on bm-b, silent since 2026-10-30, so 11 of the last 15 trading days
    # have no file at all -- and an intraday tick capture cannot be rebuilt after
    # the fact, so every missed session is permanent (marks_coverage says exactly
    # that, which is why reading it every round changed nothing). The host that IS
    # awake takes over here: --takeover returns a no-op (exit 0) the moment bm-b's
    # heartbeat is fresh again, and the 09:30-15:10 gate inside the script keeps any
    # off-hours run a no-op, so this leg costs nothing outside the window and stamps
    # its own provenance into every line it does write.
    ("marks_capture", ["python", "scripts/update_intraday_marks.py", "--takeover"]),
    # r1129: the marks lane feeds the T-35 fill verifier, and a session that was
    # never captured looks identical to one that is merely late. Classify every
    # trading day (captured / permanent hole / still pending) so the verifier's
    # rc=1 can be read as "unrecoverable" instead of "retry tomorrow".
    ("marks_coverage", ["python", "scripts/marks_coverage.py"]),
    ("t35_export", ["python", "scripts/t35_paper_export.py", "run"]),
    ("scorecard_daily", ["python", "scripts/daily_scorecard.py"]),
    # r1802: four reader faces (paper_export, strategy_scorecard, daily_scorecard, the CEO
    # page) all copy the same `capital` block, so they agree with each other even when the
    # block is wrong. This leg recomputes positions from the raw rows (qty x last_close,
    # (last_close - cost) x qty), anchors every mark on data/daily and reconciles each reader
    # face against the ledger. ~1.5s, no network. Runs after the three reader producers above.
    ("paper_equity_recheck", ["python", "scripts/paper_equity_recheck.py", "run"]),
    # r1170: the page prints the regime cap and the ticket prints the deployed book, and
    # nothing compared them. On the first RED day (cap 20%) three of six paper accounts
    # sat above it. Reads published faces only; changes no rule.
    # r1265 (bm-a): the freshness board is written near the TOP of this table, before the
    # lanes it judges update (update_zt_pool / update_heat / update_astock_daily /
    # fund_statements all run below it). Inside one chain cycle it therefore always names
    # the tail of the PREVIOUS cycle, and an update that lands outside the chain leaves it
    # a whole cycle behind: at 14:32 a `--takeover` heat snapshot wrote 2026-11-06 while
    # the 14:19 board still said 2026-11-05, so the smoke leg that compares the two faces
    # went red on a lane that was correct. Same producer-before-consumer rule as r1318:
    # the board is a CONSUMER of every lane face, so after the last lane producer
    # (fund_statements, above) and before the two human faces that quote it
    # (daily_report / ceo_live_usage) it is re-derived from the same lanes.
    # Idempotent derivation, ~0.2s, no network. The early leg stays: the ownership and
    # silence legs in between read its face.
    ("data_lane_freshness_close", ["python", "scripts/data_lane_freshness.py", "run"]),
    # r1171: ORDER MATTERS (r1318 class) -- the daily report (sec.1) and the CEO page
    # (sec.2) now QUOTE this verdict, so the producer has to run before both consumers
    # or two human faces print yesterday's sentence all round.
    ("regime_cap_vs_book", ["python", "scripts/regime_cap_vs_book.py", "run"]),
    # r1991: the cap family grew to seven faces on 2026-11-22/23 (r1964-r1990) and NOT ONE
    # of them was on this chain -- four consecutive rounds named "wire the family" as their
    # next milestone and every one of them was a contention window, so the debt just rolled
    # forward. Each of those faces reads the daily paper exports, which means a face is only
    # as new as the last time somebody typed its command by hand: the tables a reader opens
    # keep the old bar while the exports move under them (the r1322 shape, again).
    # Order is the dependency DAG, not the publish order: breach_timeline reads
    # compliance_cost + measure_sizes, binding_days reads breach_timeline, cash_vs_repo reads
    # four of them, and enforced_counterfactual reads all six. Every leg is a check first:
    # each `check` prints STALE on a moved input and CHECK FAILED on a number that no longer
    # re-derives (r1850/r1934 contract), so a fresh round pays ~4s total and a bar roll pays
    # for exactly the faces that moved.
    ("regime_cap_compliance_cost",
     ["python", "scripts/regime_cap_compliance_cost.py", "check"],
     ["python", "scripts/regime_cap_compliance_cost.py", "run"]),
    ("regime_cap_measure_sizes",
     ["python", "scripts/regime_cap_measure_sizes.py", "check"],
     ["python", "scripts/regime_cap_measure_sizes.py", "run"]),
    ("regime_cap_breach_pnl",
     ["python", "scripts/regime_cap_breach_pnl.py", "check"],
     ["python", "scripts/regime_cap_breach_pnl.py", "run"]),
    ("regime_cap_breach_timeline",
     ["python", "scripts/regime_cap_breach_timeline.py", "check"],
     ["python", "scripts/regime_cap_breach_timeline.py", "run"]),
    ("regime_cap_binding_days",
     ["python", "scripts/regime_cap_binding_days.py", "check"],
     ["python", "scripts/regime_cap_binding_days.py", "run"]),
    ("regime_cap_breach_cash_vs_repo",
     ["python", "scripts/regime_cap_breach_cash_vs_repo.py", "check"],
     ["python", "scripts/regime_cap_breach_cash_vs_repo.py", "run"]),
    ("regime_cap_enforced_counterfactual",
     ["python", "scripts/regime_cap_enforced_counterfactual.py", "check"],
     ["python", "scripts/regime_cap_enforced_counterfactual.py", "run"]),
    # r1929: section 3 of the CEO page now prints what the six seats' idle cash is worth at
    # the repo rate the desk already published, so the producer has to land before the two
    # reader faces above (paper_export -> this -> ceo_live_usage order, r1318 class).
    # Reads paper_export/latest.json + etf_book_idle_cash.json only; ~0.1s, no network.
    ("paper_cash_value", ["python", "scripts/paper_cash_value.py", "run"]),
    # r2766: the page and its day-word audit moved to the END of this table. Three faces the
    # page quotes (punctuality_write / late_sheet_price / do_or_wait) are refreshed at
    # positions 3089-3129, i.e. AFTER this line -- so on every full chain run the page was
    # written one bar behind its own inputs and its timing/execution blocks fell back to the
    # honest no-number form even when the faces could have been had. The page is the last
    # consumer in this table; it now runs after them (and after the year-gate family).
    # r1880: r1877 measured WHEN a repo quote lands (first commit whose csv reaches the
    # session) and left the page question open: the CEO page priced `spot 2026-11-19` on a
    # 11-20 page while 11-18/11-19 only arrived at 02:22 that morning -- was the page late,
    # or was there nothing to price? This leg answers it per page (priced vs the freshest
    # session already on disk at that page's own clock) and keeps the arrival history out of
    # the next round's guesswork. Runs AFTER the page writer on purpose: judging the page we
    # just wrote is the point. ~3s (git log over one csv), no network, no gate, no threshold.
    ("repo_quote_arrival", ["python", "scripts/repo_quote_arrival.py", "check"],
     ["python", "scripts/repo_quote_arrival.py", "run"]),
    # ORDER MATTERS (r1318): the panel READS fleet/machine-health.json, and the
    # hourly oversight task independently writes that file with a thin row. When
    # these legs ran after build_status, the panel was built from the thinned face
    # and then the face was healed behind it -- so the payload a person reads
    # carried a stale verdict every round, deterministically, while `check` said
    # ok (the r1290 two-face class). Producer before consumer: refresh, judge,
    # then build the panel from the judged face.
    ("machine_health_write", ["python", "Tools/machine_health_face.py", "rebuild"]),
    ("machine_health_face", ["python", "Tools/machine_health_face.py", "check"]),
    # r1249 (bm-a): the panel prints the open-fill verdict and tier as one of its paper rows,
    # but the producer was not in this table at all -- it ran wherever a round happened to
    # call it, and on 2026-11-03 that was 22 SECONDS AFTER build_status (panel 23:03:09 read
    # tier=none / day 10-30 while the gate wrote daily_bar_open / 11-03 at 23:03:31). Same
    # producer-before-consumer rule as r1318 above; the smoke leg that compares the two faces
    # is the tripwire, and it went red on exactly this ordering.
    ("t35_open_fill_verify", ["python", "scripts/t35_open_fill_verify.py"]),
    # r1591: two rounds on 2026-11-12 went on faces that quote the same business bar as
    # their input but were priced *before* that input was rewritten -- next_decision
    # answering from a permission face written by pre-rebase code, and cut_order_gap
    # priced 19:56 against a permission face rewritten 20:11. Every freshness leg keys on
    # the bar, so both read as current. This one compares the producers' own wall clock and
    # treats a missing or unparseable stamp as UNREADABLE, never as fresh. It runs last so
    # it judges the finished chain, and before build_status so the panel renders the verdict.
    ("face_input_staleness", ["python", "Tools/face_input_staleness.py", "run"]),
    ("build_status", ["python", "-m", "monitor.build_status"]),
    ("token_meter", ["python", "scripts/token_meter.py"]),
    # O-20261026-0810-bm-a 4 handed this side the fix: the heartbeat carried 25 GPU
    # keys from a dozen per-round closeouts, disagreeing by up to 13 GB, with
    # gpu_util_pct pinned to a literal 0 -- a fleet audit was reading a random
    # round's snapshot. gpu_face re-probes once and rewrites every alias from that
    # one reading, so the face is consistent without a session remembering to do it.
    ("gpu_face", ["python", "Tools/gpu_face.py", "apply"]),
    # r1133: the group repo's tip landed with a tree of 2 files (3,492 deleted)
    # because its closeout wrote the commit from a partial index. A commit-tree
    # bypasses every hook, so the only defence is a tree-count comparison; it
    # runs on this repo and on the group tree when the machine carries one.
    ("tree_shrink", ["python", "Tools/tree_shrink_guard.py", "check",
                     "--repo", ".", "--commits", "20"]),
    ("tree_shrink_group", ["python", "Tools/tree_shrink_guard.py", "check_group"]),
    # r1134: r1133 could only DETECT the wipe, after the fact. A commit-tree
    # cannot be hooked, but the push can: both repos now carry a pre-push
    # tree-shrink gate (group face: the gap was that it had no pre-push at all).
    # This leg proves the gates are installed and identical to the committed
    # source, so a machine that "has the file" but never installed it shows red.
    ("tree_shrink_gates", ["python", "Tools/tree_shrink_guard.py", "check_gates"]),
    # r1314: fleet/machine-health.json is written by three machines' oversight task and
    # read by the panel, and on 2026-10-28 one bad payload became a nesting generator
    # ({"value": [{"value": [...]}]}) that made build_status fail SOFT -- the panel showed
    # fewer machines instead of saying UNKNOWN. bm-b landed the reader contract
    # (Tools/machine_health_face.py) and asserted it in smoke, but a gate nobody runs on
    # a schedule is a receipt, not a gate: this leg runs that same module's fail-closed
    # check, so the face is judged every round (smoke only runs when a session runs it).
    # r1315: gating alone would go red every hour. The hourly oversight writer is a
    # SEPARATE code face that emits a partial row (no `cpu`, no `gpu.util`), so the
    # face is complete at the end of a round and thin by the next one -- the gate would
    # then report INCOMPLETE for a machine that is fine, and the "fix" would be to
    # loosen the gate again. So the chain REFRESHES first (derive every entry from that
    # machine's own heartbeat, heal thin foreign rows) and then judges. Write is local:
    # it never invents a reading, a machine with no heartbeat keeps its row and reports
    # the gap.
    # r1318: those two legs moved ABOVE build_status -- see the note there. Running
    # them here healed the face after the panel had already copied the thin verdict.
    # D-20261028-04 asked this firm to sweep every resident script for a `..\..`
    # climb or a pasted group-tree mirror. A sweep done once answers "was it clean
    # on 10-28"; the defect is reintroduced the next time somebody writes a script
    # in a hurry, so the census runs every round and goes red on a new offender
    # (r1266: a verdict only in a receipt is not a gate). Costs ~4s over 2,100 files.
    ("group_root_sweep", ["python", "scripts/group_root_sweep.py", "run"]),
    # D-20261028-11 added two shapes to that rule: PowerShell reading .Path off a
    # Get-Item result (an empty group root that still reports OK) and prereg freshness
    # gates hashing WORKTREE bytes on an autocrlf checkout. Both are measured every
    # round. The second is a census and not a verdict: a constant matching neither
    # digest means the artefact was amended after the freeze, which is not a dialect
    # bug -- the r1324 first cut printed a clean face because its fixture could not
    # tell the two states apart at all.
    # ~2s over 8.5k files, no network.
    ("group_root_dialect_census", ["python", "scripts/group_root_dialect_census.py"]),
    # r1319: the pool's survivorship face. Read-only over data/daily (~4s) and
    # deterministic, so the cost is a file walk, not a re-run. What it buys: the
    # standing "pure survivor pool" caveat gets a number every round, and a symbol
    # that stops printing (delisting, or a collector that silently gave up) is
    # named on the day it happens instead of being inherited from a memo.
    ("etf_pool_survival", ["python", "scripts/etf_pool_survival.py", "run"]),
    # r1321/r1322: reader text. r1320 caught a published caveat that read "13.5%% vol"
    # and fixed it with a gate on that one face's output; this census sweeps every
    # reader-facing face (~13k files, ~7s) and gates the two buckets a reader opens --
    # JSON live faces and markdown prose under docs/ -- while naming (not rewriting)
    # machine strings, frozen evidence and the append-only pool record. r1322 wired it:
    # the first cut printed a chain leg in its comments that did not exist, and its
    # markdown pass labelled every .md "doc-prose" then gated only live-face, so the
    # CEO page itself was never checked.
    ("reader_text_audit", ["python", "scripts/reader_text_audit.py", "run"]),
    # r1326: the card's headline (book beats its own static class mix by +6.36pp/yr) was
    # priced on ONE decision calendar, and r1325 had just shown on this same book why that
    # is not a decision -- an arm that improved everything on the production calendar
    # reversed on 70% of four phase-shifted ones. The face re-prices the premium across
    # four phases; the leg runs its gate (criteria echo + verdict recomputed + four
    # distinct decision signatures), which is a JSON read, not another engine run.
    ("premium_phases", ["python", "scripts/etf_book_premium_phases.py", "--check"],
     ["python", "scripts/etf_book_premium_phases.py", "run"]),
    # r1426: the check that refuses the desk's own book (Y4 top-2 year share) cannot
    # adjudicate 3 of its 4 arms, so the objection rested on a ruler nobody could trust.
    # The leg is the gate on that comparison: it re-derives which calibers are trusted and
    # what the composite word is FROM THE PUBLISHED ROWS (a JSON read, no repricing), and
    # fails if the face's trust list, primary caliber or composite word no longer follows
    # from its own cells -- the r1290 class, a reading left on disk describing older data.
    # r1917: the third element above does NOT own this face's freshness, and the face proved
    # it by sitting on 2026-11-08 for fourteen days: `run` refuses (rc3 "repriced cells differ
    # from r1425's published cells") because the face is an identity anchor, so the refresh
    # branch -- paid only when the check says stale -- is unreachable here. Consequence found
    # the hard way: its `capacity_cny_1day_5pct` still prints 48,664,681 while YEAR-GATE and
    # every page have said 22,411,607 since 2026-11-20 (the field is a snapshot pointing at
    # YEAR-GATE, not a live reading). Do not read capacity from this face; read
    # `etf_book_scale_floor.published_capacity()` or YEAR-GATE itself.
    ("year_caliber", ["python", "scripts/etf_book_year_caliber.py", "check"],
     ["python", "scripts/etf_book_year_caliber.py", "run"]),
    # r1427: a refusal is only as good as the ruler behind it. The phase gate now re-reads
    # every book through the calibers r1426 proved self-adjudicable, and this face is the
    # operator sentence that says which refusals survive that re-read. It copies receipts
    # only (no repricing, milliseconds), so it is regenerated every round -- a reading left
    # on disk is the r1290 class: the pool stops being empty and the sentence still says
    # "no candidate passes its calendar".
    # r1435: the sentence "refused at years_for_half median 2" has been on the board for
    # thirty-nine rounds, always read as front-loading -- but the ruler sorts the year nets
    # descending and is order-free, so it never claimed a direction. This leg re-derives
    # every published sentence FROM ITS OWN YEAR TABLE before the face below consumes it
    # (pure JSON read, no repricing), so a stale receipt or a hand-typed "front-loaded"
    # turns red instead of feeding the operator sentence again.
    # r1917: this receipt is the input of supply_calendar's `half_year` sentence, and nothing
    # on the chain regenerated it -- a hand run inside this round moved 2025's share and left
    # `supply_calendar_face.py --check` red ("half_year does not re-derive from the receipt").
    # That is the same cascade the supply_calendar writer at the top of LEGS warns about, seen
    # from the other side. Paid here (65s), and the consumer is rebuilt right after it so the
    # sentence and the receipt it quotes are one generation.
    ("half_year_provenance_write", ["python", "scripts/etf_book_half_year_provenance.py"]),
    ("half_year_provenance",
     ["python", "scripts/etf_book_half_year_provenance.py", "check"]),
    ("supply_calendar_refresh", ["python", "scripts/supply_calendar_face.py", "run"]),
    # r1436: r1435 named the years that make up the half (2025 for all three refused
    # books), but nothing said whether that year is READABLE -- it is the newest full
    # year, a gold year, and the top-2 share moves with the decision phase. This leg
    # re-derives the verdict from its own receipt: 2025 net +43.0pp on the first phase
    # falls to 22.3pp on another (spread 20.7pp > 15 -> PHASE_FRAGILE), 3x toll still
    # leaves 39.3pp (cost is not the issue), and the commodity sleeve collected 18.56pp
    # of the 50.92pp its own equal-weight buy-and-hold would have paid (the book held
    # LESS gold beta than passive, not more). ~1s, reads only the published receipt.
    # r1918: the check re-derives from its own rows, so it stays green on a receipt priced
    # two weeks ago -- the exact r1850 shape. It now measures its cutoff against the panel's
    # own last bar and says STALE (8s incl. the 6.5s panel scan), so the writer below is paid
    # only when the receipt is genuinely behind. The 49s repricing writes the receipt.
    ("book_2025_repro", ["python", "scripts/etf_book_2025_repro.py", "check"],
     ["python", "scripts/etf_book_2025_repro.py", "run"]),
    # r1443: r1442 measured one flattering arm (flip drawdown_60, +87bp) on a single
    # decision phase and named a phase sweep as its own next step. This leg re-derives the
    # 5-book x 4-phase press from its receipt: the flip is up in 85% of 20 cells with a
    # median +1.25pp, but the control arm's own phase IQR is 2.54pp (3.35pp on the
    # production cell itself) -> PHASE_FRAGILE, i.e. not separable from the grid. Read-only
    # JSON plus a recompute of the frozen rule; the 44-cell repricing runs only with `run`
    # in its own round (~2 min). r1918: that round never existed, so stale now names itself
    # STALE and the chain pays the ~2 min repricing when, and only when, it says so.
    ("sign_flip_phase", ["python", "scripts/etf_sign_flip_phase_test.py", "--check"],
     ["python", "scripts/etf_sign_flip_phase_test.py", "run"]),
    # r1657: the calendar face itself now runs at the head of the chain, so the
    # audit and the faces it quotes are built from one generation (see the
    # supply_calendar/supply_candidates pair above compute_audit).
    # r1460: the supply calendar names the refusal but never says how far away it is, and a
    # refusal with no distance cannot be told apart from "we do not know" -- is the desk
    # waiting a month, a year, or a new family? Every calendar check is a function of seven
    # annual numbers, six of them finished, so each refusal has a distance in the only number
    # that can still move (this year's return) and a hurdle for the months left. Reads
    # published receipts only; the flip point is found by RUNNING candidate_year_gate's frozen
    # rule, never by algebra. Live: adopted book is 1.24pp of 2026 away (remaining cohort must
    # return 1.22%), all_classes 6.80pp away, and one candidate whose single-phase block says
    # ADMIT while the phase median refuses it is printed as READINGS_DISAGREE instead of a
    # clean pass (E206 class). `run` form: every input republishes as prices move, so a frozen
    # receipt would go stale on its own (r1290 class); 0.4s, pure JSON reads, no panel.
    ("calendar_distance",
     ["python", "scripts/etf_book_calendar_distance.py", "run"]),
    # r1461: calendar_distance answers "how far", but the desk's only printed path to
    # passing Y4 was to wait for the year. This leg prices the levers that decide WHICH
    # years carry the book (width / rebalance / vol target, one at a time) against the
    # same frozen gate, after forcing the control arm to reproduce the published
    # calendar rows. `check` re-derives every published verdict from the receipt's own
    # rows; it does not reprice the panel, so it stays milliseconds (r1290 class).
    # r1921: and that is exactly why it needs a writer -- the receipt sat at 2026-11-06
    # while the panel ran to 2026-11-20, and every sentence it printed still re-derived
    # from itself. The gate is the panel clock: 9.5s no-op, 51s twelve-arm repricing.
    ("concentration_levers_write",
     ["python", "scripts/etf_book_concentration_levers.py", "refresh"]),
    ("concentration_levers",
     ["python", "scripts/etf_book_concentration_levers.py", "check"]),
    # r1928: concentration_levers named two ADMIT arms whose margins against the 0.70 line
    # were 0.32pp and 0.09pp, and then cost-stressed only the one its summary recommended,
    # at exactly one other rung. This leg prices every line-clearing arm (plus the nearest
    # refusals) on a 10/20/30bp ladder: the 10bp rung is quoted from the published face and
    # never recomputed, the 20/30bp rungs re-derive their own yearly rows, so a difference
    # is a difference in cost and never in the gate. `check` re-derives the verdict from
    # the receipt's own rungs (0.1s, no repricing).
    ("admit_cost_ladder_write",
     ["python", "scripts/etf_book_admit_cost_ladder.py", "refresh"]),
    ("admit_cost_ladder",
     ["python", "scripts/etf_book_admit_cost_ladder.py", "check"]),
    # r1462: concentration_levers recommended exactly one arm (rebalance 10 bars, ADMIT at
    # 10bp) and then said it turns CONDITIONAL at 20bp. This leg is the adoption round that
    # sentence asked for: the rule is priced on five decision calendars x two cost
    # assumptions, with the frozen criteria and the control book's own phase dependence
    # printed. `check` re-derives every cell verdict and the cost arithmetic from the
    # receipt's own rows (0.2s, no repricing).
    # r1921: same writer gap, same gate -- 11.4s no-op, 68s five-phase repricing.
    # r2160: MOVED below the `etf_nobond_vt` writer. The control arm reproduces a book
    # priced on its own bar, and this face was read before the leg that rewrites that
    # book: on the first round after a panel advance the two faces were one bar apart, so
    # the control read as broken and no writer could ever clear it (a permanent red).
    # r1463: the whole permission arc (r1451..r1459) prices how BIG the order may be and
    # never what it PAYS above the basket it buys. This leg re-derives the entry premium
    # from the ticket's own bar and that session's IOPV (0.3s, no repricing).
    ("premium_leak",
     ["python", "scripts/etf_book_premium_leak.py", "check"]),
    # r2781: `NO_IOPV_SNAPSHOT` was answered as "data plane" two layers deep -- a late
    # session writer (heals) and a self-feeding fallback universe (does not). This leg
    # sits behind the writer above so the audit always reads the board the day produced.
    ("etf_premium_universe_audit",
     ["python", "scripts/etf_premium_universe_audit.py", "check"]),
    # r1510: premium_leak prices ONE board. Two boards are on disk now and nothing joined
    # them, so "is the toll on this sheet getting cheaper or dearer" had no artifact. `check`
    # re-derives every published rate/Cny/total from the two faces and refuses drift (0.1s).
    # r1606: it carried `check` and NO producer -- hand-run, so the page froze on
    # 2026-11-06/11-10 while two newer boards sat on disk (the r1471/r1594 reader-with-no-
    # writer class, a second copy inside one round). Its producer also refuses to subtract
    # rates struck against different denominators -- which is exactly what the newest pair
    # (an IOPV board vs a published-NAV board, one leg on the 11-13 NAV) would have printed
    # as a market move.
    ("premium_session_delta_write",
     ["python", "scripts/etf_premium_session_delta.py", "run"]),
    ("premium_session_delta",
     ["python", "scripts/etf_premium_session_delta.py", "check"]),
    # r2213, moved here by r2668: the premium book's NAV board is one batch stamp for 1,676
    # rows with no per-row date, so "which day is this number from" used to be answered by
    # trusting a label. This face asks each instrument's own price path instead. The probe is
    # local (~2s, re-derives every printed label); the writer costs one network sweep (~90s,
    # 42 throttled requests, no panel touch). It reads data/etf_premium/snap/ and the day's
    # ticket, both written earlier in this table.
    #
    # Why it moved (r2668): premium_choice prices its denominator-date evidence from this very
    # face. On 2026-12-09 the ticket advanced to 12-09, the nav face was still 12-08, and the
    # choice face rebuilt against it -- so the same pass ended with premium_choice red and only
    # the NEXT round's chain could clear it (writer-after-reader, the r1651/E569 class).
    # Running the producer first makes one pass enough.
    #
    # r2214: the flag is spelled `--sample=0`, not `--sample 0`. Tools/chain_writer_audit.py
    # keys a writer to its reader on (script, scope), and scope drops flags but keeps bare
    # positional tokens -- so `--sample 0` gave the writer scope ("0",) while its check had
    # scope (), and the census reported WRITER_MODE_EXISTS_NOT_ON_CHAIN for a face that was in
    # fact paired. One `=` is what makes the two legs the same subject.
    ("etf_nav_source_dating",
     ["python", "scripts/etf_nav_source_dating.py", "check"],
     ["python", "scripts/etf_nav_source_dating.py", "run", "--sample=0"]),
    # r1835: the CEO page now answers "buy a cheaper twin instead?" with this face
    # (etf_book_premium_choice, r1775), and the face still had NO producer -- hand-run only, so
    # the page quotes whatever ticket and snapshot a human last ran it on (the r1282 class this
    # chain has already paid for twice). A build costs ~50s and its inputs move about once a
    # trading day, so the writer is content-gated on inputs only (ticket bytes + snapshot bytes
    # + a daily-panel census + this and the swap module's own bytes, no clock): unchanged =>
    # SAME_INPUTS in 1.4s and neither file touched; anything moving => INPUTS_CHANGED and the
    # build runs. `--check` re-derives the published arithmetic from those same inputs.
    ("premium_choice_write",
     ["python", "scripts/etf_book_premium_choice.py", "--if-stale"]),
    ("premium_choice",
     ["python", "scripts/etf_book_premium_choice.py", "--check"]),
    # r1530: the ten faces below carry `check` legs only, and a check can prove a face is
    # self-consistent with the world it was built in -- never that the world moved on. The
    # entry, the gap history and the trigger therefore sat on the 2026-11-06 close while the
    # sheet printed "today the spread is +8.67pp", for four sessions (r1345 wrote the trap
    # down for three other legs: a gate permanently red on inherited state). This leg names
    # each face's producer and the bar the OFFICIAL calendar says it must be on, so it says
    # STALE (a refresh buys it) rather than INCONSISTENT (a refresh would hide a bug), and its
    # declared refresh pays the producers in dependency order -- one heal point for the section
    # (~0.1s fresh, and nothing is re-derived when everything is on the bar).
    ("swap_freshness",
     ["python", "scripts/etf_book_swap_freshness.py", "check"],
     ["python", "scripts/etf_book_swap_freshness.py", "run"]),
    # r1536: the sheet answered "when is the next decision bar" three ways -- 2026-11-11 twice
    # and 2026-12-08 once, 19 trading days apart, and the odd one out was not on the grid at
    # all (calendar index 8779, 8779 % 20 == 19). This leg re-derives every printed answer
    # against the anchor the sheet itself publishes and the OFFICIAL calendar (0.2s) and
    # declares a refresh, which re-derives the clock after the faces it reads have moved.
    ("next_decision",
     ["python", "scripts/etf_book_next_decision.py", "check"],
     ["python", "scripts/etf_book_next_decision.py", "run"]),
    # r1538: `next_decision` gives the clock one source; the LEVERAGE still keeps a second
    # one. k_schedule starts counting 126 panel rows into the book (official phase 7) while
    # the book re-decides on phase 0, so all 35 of the ledger's k changes land on bars the
    # book does not re-decide. This leg re-reads that claim from the ledger and the twenty
    # priced phases (0.2s); the run rebuilds the book (~1.5min).
    ("k_grid",
     ["python", "scripts/etf_book_k_grid.py", "--check"],
     ["python", "scripts/etf_book_k_grid.py", "run"]),
    # r2779: the ticket's `floor_source.decision_date` is not a "last measured" stamp -- it
    # is the decision bar the permit signs for, and before that bar it is a FUTURE date
    # (TICKET-2026-11-12 was generated 11-13 carrying 12-09). r2777 read the 19-session
    # distance as "three weeks without a re-measurement"; this leg re-derives the label
    # series, the RELABEL event that proves the label rolled while the permit did not, the
    # 20-session grid, the under-deployed capital over the frozen stretch, and whether the
    # grid bar caught up (it widened). It sits after its producers -- order, size rulers,
    # floor ledger, production sheet, next decision -- so one chain run reads them fresh.
    ("etf_book_floor_refresh_cadence",
     ["python", "scripts/etf_book_floor_refresh_cadence.py", "check"],
     ["python", "scripts/etf_book_floor_refresh_cadence.py", "run"]),
    # r1541: the page prints the bar it was priced on and the bar its numbers are cut at, but
    # BOTH are copied out of the ticket while the page is built -- printed alone they compare
    # one document with itself. This leg walks the path the published page names and re-reads
    # that file from disk, so a page whose ticket advanced (or was pruned) says so (0.2s); the
    # refresh is a page rebuild, which is a no-op on a host that is not the writer.
    ("ceo_page_ticket_days",
     ["python", "scripts/etf_book_ceo_page.py", "check-ticket-days"],
     ["python", "scripts/etf_book_ceo_page.py", "run"]),
    # r1542: the card is the third paper and it was only ever asked for its PRICING day, so a
    # card priced on today's bar with numbers cut a session earlier still rode along on the
    # SAME_DAY boolean. This leg walks the page's `sources.card` path and reads BOTH days off
    # that file, so a card that fell behind says so (0.2s); the refresh is a page rebuild,
    # which is a no-op on a host that is not the writer.
    ("ceo_page_card_days",
     ["python", "scripts/etf_book_ceo_page.py", "check-card-days"],
     ["python", "scripts/etf_book_ceo_page.py", "run"]),
    # r1533: the CEO page declares ONE bar at the top and every section below it carries its
    # own (2026-11-11: headline 2026-11-10, capital 11-09, entry gate 11-06, cost tape 10-30,
    # 19 sections with no date at all). A reader takes the headline for the whole page, and
    # the legs that compare a section against a re-derived face then fail on a difference that
    # is a different day. This leg keeps the per-section answer current so those legs can name
    # the bar instead of guessing (0.2s, reads the page JSON only).
    ("live_book_section_bars",
     ["python", "scripts/live_book_section_bars.py", "check"],
     ["python", "scripts/live_book_section_bars.py", "run"]),
    # r2383: the leg above names WHICH sections are behind, but "behind" has two causes that
    # need opposite responses -- a writer that never ran (chaseable) and a writer that ran and
    # printed the old bar anyway (not chaseable). Measured 2026-12-02: alias_census /
    # harvest_census / alias_stability sat 8-10 sessions behind while their own legs returned
    # rc0, i.e. three green legs over three fortnight-old artifacts (r2324/r1850 class). This
    # leg joins the page's off-headline list to each artifact's mtime so that silence counts.
    ("section_artifact_age",
     ["python", "scripts/section_artifact_age.py", "check"],
     ["python", "scripts/section_artifact_age.py", "run"]),
    # r1668: knowing which bar each section priced does not answer whether its sentences say
    # so. Five rounds repaired a "今天" printed over another bar by hand, each one found by eye
    # after the paper was out. This leg reads the published page the reader opens and fails
    # when a today-word sits on a bar that is not the page's own day (and refuses to read a
    # today-word with no date beside it as clean). Reads the artifact only (0.2s).
    ("live_book_day_words",
     ["python", "scripts/live_book_day_words.py", "check"],
     ["python", "scripts/live_book_day_words.py", "run"]),
    # r1672: the same question on the second paper the CEO opens. The one-pager printed
    # 「今日 +¥0（对比 2026-11-13）」on a Saturday -- the reader's day had no session and the
    # number was Friday's. The rules here are this page's own (24 of them), and a printed date
    # no rule claims stays unmapped, so a reworded sentence turns this leg red and names the
    # line rather than passing quietly. Reads the published artifact only (0.2s).
    # r1464: premium_leak priced WHAT the ticket pays above the basket but could not answer
    # "is 23% high?" (one observation of history). The answerable question is relative: the
    # same basket is sold under several tickers on the same board. `check` re-reads the board
    # and refuses a face that quotes a sibling at a premium the board does not carry, whose
    # label phrases resolve nothing, or whose totals do not add up line by line (0.2s).
    ("sibling_entry",
     ["python", "scripts/etf_book_sibling_entry.py", "check"],
     ["python", "scripts/etf_book_sibling_entry.py", "run"]),
    # r1465: sibling_entry prices ONE session, so it cannot tell a permanent toll from an
    # episode -- and those are different trades. `check` re-derives both tickers' gap
    # history from the local panels, re-pins the NAV-base constant on today's IOPV pair,
    # and refuses a face whose reconstruction does not land on the anchor or whose
    # verdict drifted (0.4s).
    ("sibling_gap",
     ["python", "scripts/etf_book_sibling_gap.py", "check"],
     ["python", "scripts/etf_book_sibling_gap.py", "run"]),
    # r1466: sibling_gap answers "does the gap repeat" and leaves the reader holding a sheet
    # with two numbers and no next action. This leg re-derives the trigger from the gap
    # face's own reconstruction: the round-trip toll as the action price, the measured
    # lifetime of a comparable episode, and the word that says act-now / any-bar / nothing.
    ("swap_trigger",
     ["python", "scripts/etf_book_swap_trigger.py", "check"],
     ["python", "scripts/etf_book_swap_trigger.py", "run"]),
    # r1467: the trigger above and the permission trim (r1455) are two sections on one sheet
    # and each ignores the other -- the trim sells 65 lots of a leg the swap line sells whole,
    # and the swap's CNY gain is priced on the size the floor refused. This leg nets them into
    # one order and re-derives it (trim-sized sells, merged sibling buy, lot residue, baskets).
    ("swap_stack",
     ["python", "scripts/etf_book_swap_stack.py", "check"],
     ["python", "scripts/etf_book_swap_stack.py", "run"]),
    # r1522: the trigger, the netted order and the action table all price the swap on the way
    # IN (toll_pp = 2 sides). A round trip is four sides -- sell the leg, buy the sibling, then
    # sell the sibling and buy the leg back -- and the second half was never on the sheet, so
    # a reader could not tell whether the gap being harvested is two or four times the toll.
    # This leg re-derives the way-out price on the notional that actually traded (JSON reads).
    ("swap_toll",
     ["python", "scripts/etf_book_swap_toll.py", "check"],
     ["python", "scripts/etf_book_swap_toll.py", "run"]),
    # r1529: the sheet prints two tolls half a page apart -- 0.16 in the trigger, 0.32 in the
    # way-out face -- and calls both of them a round trip. This leg re-derives the three scopes
    # from the side counts and the ticket's cost, and refuses a face whose decision threshold is
    # not the exit scope or whose totals grew a combined figure (0.3s, two JSON reads).
    ("toll_scope",
     ["python", "scripts/etf_book_toll_scope.py", "check"],
     ["python", "scripts/etf_book_toll_scope.py", "run"]),
    # r1523: r1522 priced the way out on the same close as the way in -- "prices unchanged" was
    # a caveat, not a measurement. This leg re-derives the forward price path of the same pair
    # (does the gap ever hand the travelled pp back inside one grid) off the sibling-gap series,
    # and refuses a payload whose net is not "median narrowing minus four sides" (1s, JSON reads).
    ("swap_convergence",
     ["python", "scripts/etf_book_swap_convergence.py", "check"],
     ["python", "scripts/etf_book_swap_convergence.py", "run"]),
    # r1524: the sheet prints a CNY gain from entering the gap (r1467) and a measured path for
    # the same pair (r1523) half a page apart, and nothing says they are one gap read twice --
    # a reader can add them (and count the discount twice) or subtract them (and compare a size
    # with a frequency). This leg re-derives the pairing and refuses a payload that carries a
    # combined number at all (0.1s, JSON reads).
    ("swap_effect",
     ["python", "scripts/etf_book_swap_effect.py", "check"],
     ["python", "scripts/etf_book_swap_effect.py", "run"]),
    # r1525: r1524 left that discount written in money. This leg re-derives the share count
    # (level / the price the book actually paid), the lot caliber and the residue, and refuses
    # a face whose realised guard says the number landed in the ledger (0.1s, JSON reads).
    ("swap_units",
     ["python", "scripts/etf_book_swap_units.py", "check"],
     ["python", "scripts/etf_book_swap_units.py", "run"]),
    # r1526: every face above prices ONE exchange, and three of them say in the same breath
    # that the tracking difference of the sibling is "not priced here". This leg re-derives the
    # carry of HOLDING it -- drift per year with a Newey-West band, the power floor that says a
    # fee-scale question is unanswerable on this sample, and the fund concentration the merge
    # created while the basket count stayed the same (0.2s, panel reads).
    ("swap_track",
     ["python", "scripts/etf_book_swap_track.py", "check"],
     ["python", "scripts/etf_book_swap_track.py", "run"]),
    # r1468: the netted order prints three rows but declares a book that moved in six places --
    # the trim table's own five sells never became rows, so typing the sheet leaves CNY 67,289
    # of refused names unsold; and once the swap executes, the account no longer matches the
    # sheet at all. This leg writes the post-execution book down (one ledger row per decision
    # bar) and re-derives both the reconciliation and the base divergence (0.1s, JSON reads).
    ("positions_ledger",
     ["python", "scripts/etf_book_positions.py", "check"],
     ["python", "scripts/etf_book_positions.py", "run"]),
    # r1483 (T29): the ledger used to record an execution bar the price panel had no closes for,
    # and the replay then marked the lots on an older close -- printing the fill-to-close
    # distance as an "engine identity gap" that turned a smoke leg red. Each bar is now either
    # priced by every held leg or named UNPRICED (no valuation, no identity verdict). This leg
    # reproduces that condition on the real products with the panel truncated (2s, JSON reads).
    ("positions_unpriced_bar",
     ["python", "scripts/etf_book_positions_unpriced_repro.py"]),
    # r1472: r1456/r1471 leave one sentence standing -- the sheet obeys the floor but the
    # RULE's own decision bar sizes above it, so the trim must be re-applied every bar. That
    # is an event, and nobody had ever counted how often it fires: on the control arm 90.4%
    # of decision bars stand above the floor (11.1/year), so "the sheet obeys the floor" is a
    # claim about a person. This leg re-derives the phase x cost grid that prices the
    # alternative (vol_cap=floor) and refuses a receipt whose verdict does not follow from its
    # own summary, whose candidate cells carry anything but the published floor, or whose
    # frozen criteria were edited after the run (0.1s, JSON reads, no repricing).
    # r1917: the phase x cost grid prices the alternative (vol_cap=floor). 30.5h old, and the
    # check below re-derives its own summary -- so nothing on the chain was responsible for
    # regenerating it (r1594/r1471 shape). `run` is 75s and writes the grid first.
    ("floor_memory_write", ["python", "scripts/etf_book_floor_memory.py", "run"]),
    ("floor_memory",
     ["python", "scripts/etf_book_floor_memory.py", "check"]),
    # r1473: r1472 ended on "which version of the rule was the floor issued against". The
    # rulers receipt answers it from its own cells -- k*beta == beta_target on every one, so
    # the floor is beta_TARGET / max(beta): a measuring tape, not a rule version. This leg
    # re-derives the 2x2 (window x universe) and refuses a receipt whose split does not add
    # up to its own headline gap (0.1s, JSON reads, no repricing).
    # r1620: the same face needed a writer, and `check` cannot be one -- it re-derives from
    # the *same* two receipts, so it is green by construction while the published
    # evidence_cutoff sits on whatever day somebody last ran `run` by hand. r1619 put the
    # rulers writer on the chain and this face stayed one day behind, which the page prints
    # next to the book's own date. `refresh` gates on the upstream cutoff (not the clock) and
    # must sit after both writers it prices: etf_book_size_rulers_write (step ~379) and
    # rebalance_permission_write (step ~773) are both far earlier, so this is same-bar.
    ("floor_provenance_write",
     ["python", "scripts/etf_book_floor_provenance.py", "refresh"]),
    ("floor_provenance",
     ["python", "scripts/etf_book_floor_provenance.py", "check"]),
    # r1440: forty rounds read the calendar and the order page as two separate
    # subjects. This leg puts them in one sentence from receipts only (no
    # repricing): today the ticket executes nobond_vt08_adopted at book_weight
    # 0.460 (CNY 459,796 in 5 names + GC001 cash) while the same desk's supply
    # calendar says CONDITIONAL (years_for_half median 2 vs line 3) -- and the
    # object the gate judged is the book BEFORE the beta 0.20 + cash wrapper.
    # `run` form on purpose: a leftover receipt goes stale when tomorrow's ticket
    # arrives (r1290 class); the leg is pure JSON reads, milliseconds.
    ("execution_admission_gap",
     ["python", "scripts/etf_book_execution_admission_gap.py", "run"]),
    # r1445: the year gate counts a partial year as a year on all four checks. That is
    # protective where the check asks for a booked loss (Y3) and a gift where it asks what
    # a typical year looks like (Y1/Y2/Y4) -- and in the published set the SAME artifact
    # both grants three ADMITs and denies one. `run` form (0.13s, pure JSON reads over four
    # receipts): every year block is republished as prices move, so a frozen receipt face
    # would go stale on its own (r1290 class). Nothing here is adopted; production is A.
    ("partial_year_caliber",
     ["python", "scripts/etf_book_partial_year_caliber.py", "run"]),
    # r1446: the two receipts above are true and a desk cannot hold both at once -- the
    # caliber dispute (r1445) says the gate is one decision away from disagreeing with
    # itself, the forward read (r1444) says the deciding check is decorative. This leg
    # answers the question that actually lands on 2026-11-11: the executed book's word is
    # INVARIANT (A/B/P all CONDITIONAL, 71.08% vs 72.78% against a 70% line), so the
    # caliber argument cannot move the money; meanwhile the construction the ticket prices
    # is one of four gift arms whose ADMIT exists only because a partial year counts as a
    # year. `run` form (0.01s, pure JSON reads): every input republishes as prices move
    # (r1290 class).
    ("supply_gate_decision",
     ["python", "scripts/etf_book_supply_gate_decision.py", "run"]),
    # r2121: the book prints two words about the same ¥1,000,000 ticket on the same close
    # -- TRADABLE_AT_1000000 (whole lots fit) and CONDITIONAL (Y4_top2_share) -- and no
    # face joined them, so a reader could take the lot word as a permission. This leg
    # elects the authoritative receipt (the one read on the close the ticket is priced
    # on) and prices the only question that decides whether re-sizing is a fix: the top-2
    # share at five capitals, recomputed (0.1s), because a ratio cannot be bought down.
    # Writer runs first so the reader on ceo_live_usage's page judges the same world.
    ("permission_vs_size_write",
     ["python", "scripts/etf_book_permission_vs_size.py", "run"]),
    ("permission_vs_size",
     ["python", "scripts/etf_book_permission_vs_size.py", "check"]),
    # r2124: r2121 closed the money half (no capital from 250k to 4M buys the year test
    # down) and left the lever half open -- the frozen grid is 4 widths x 3 rebals and the
    # year line had only ever been computed for the adopted cell. This leg prices it: the
    # line is reachable in SHAPE (n=3 rotated every 10 bars, top-2 67.97% against 70.00%)
    # but that book's one-day capacity at 5% participation is 0.14e8 under a 0.20e8 floor,
    # and holding 5 names cannot reach it (70.54%, 0.54pp short). The lever is TIME: at
    # every width R10 < R20 < R40. `check` is pure JSON reads and says STALE when the
    # source face re-derives, so the 62s engine run is only paid on drift (r1850/r1935).
    ("year_line_reach_write",
     ["python", "scripts/etf_book_year_line_reach.py", "run"]),
    ("year_line_reach",
     ["python", "scripts/etf_book_year_line_reach.py", "check"]),
    # r1447: r1446 left one question open -- is the weight in force (0.460253) even the
    # weight of a rule that was graded? This leg re-derives the published size-provenance
    # receipt from the ticket and its own inputs (same decision grid as the ticket, beta
    # rule repriced, graded book's vol rule repriced, five identity legs: k / names /
    # constant / priced bar / decision bar). `--check` form (0.2s, ticket + JSON only):
    # the 2-minute repricing runs only with `run` in its own round, and a drifted receipt
    # turns this leg red instead of leaving a stale gap on disk (r1290 class).
    # r1638: r1447 shipped this as check-only, so the receipt on disk aged every session and
    # the check leg (correctly) went red on 2026-11-13's first smoke -- a face with a reader
    # and no writer (r1471/r1619 family). The 2-minute repricing is cheap enough to be a chain
    # leg, and it runs BEFORE the check so the two judge the same world.
    ("live_size_provenance_write",
     ["python", "scripts/etf_book_live_size_provenance.py", "run"]),
    ("live_size_provenance",
     ["python", "scripts/etf_book_live_size_provenance.py", "--check"]),
    # r2333: this face reproduces the book's beta on two panel sims and publishes the graded
    # arm that `etf_book_size_rulers_decision` copies its identity from -- but no leg ever
    # wrote it, and its `--check` used to print the receipt and return 0 no matter what was
    # on disk. On 2026-11-30 it still read `published_path_beta` 0.43624 for 2026-11-27 while
    # the ticket in force was priced on 0.437991, so the size-rulers face published
    # IDENTITY_BROKEN that its own check could not reproduce (two smoke reds, r1850 family).
    # It now sits right after the provenance writer it reads, with a 0.2s ticket probe in
    # front of the ~60s rebuild (r1345: pay the writer only when the probe says STALE).
    ("etf_book_class_beta_split",
     ["python", "scripts/etf_book_class_beta_split.py", "--check"],
     ["python", "scripts/etf_book_class_beta_split.py", "run"]),
    # r1480: every sheet this book publishes assumes it is filled at the open of the very
    # bar it was decided on, and nothing had ever priced being late. This leg re-derives
    # the published delay/punctuality receipt from its own cells (control reproduces the
    # engine to 1e-12, money is each row minus its own control, the verdict follows from
    # the phase cells, the headline quotes the phase cell). `check` reads the published
    # JSON only (~0.1s); the 14-minute repricing runs with `run` in its own round.
    # r1920: that round never existed -- 14 minutes is exactly why. `refresh` owns it now:
    # ~8s no-op while the panel has not moved, the full repricing only when it has, and the
    # check below grades whatever it left behind.
    ("punctuality_write", ["python", "scripts/etf_book_punctuality.py", "refresh"]),
    ("punctuality", ["python", "scripts/etf_book_punctuality.py", "check"]),
    # r1488: r1486 showed the vol-target rung cannot both clear Y4 and buy drawdown, and
    # left "is the RULE wrong, not the rung?" open. This leg re-derives the published
    # de-risking-rule receipt from its own rows: every verdict from the row's years, every
    # phase claim from the phase cells, the mechanism deltas against the control, and the
    # resolvability block from the same cells (a spread that crosses the 70% line is
    # unresolvable, never a quiet pass). `check` reads the published JSON only (~0.1s);
    # the ~100s repricing runs with `run` in its own round.
    # r1917: "is the de-risking RULE wrong, not the rung" -- 14.9h-old receipt, check-only.
    # `run` is 85s (panel repricing) and writes the rows this check then re-derives verdicts
    # from, so a resolvability spread that crosses the 70% line cannot sit unnoticed either way.
    ("derisk_rule_write", ["python", "scripts/etf_book_derisk_rule.py", "run"]),
    ("derisk_rule", ["python", "scripts/etf_book_derisk_rule.py", "check"]),
    # r1481: the punctuality arm prices the *policy* ("every sheet one open late"). The
    # desk holds one sheet and needs its own price, so this face prices each decision bar
    # separately and then proves the locals add up to that policy arm (residual on the log
    # level -- measured, not assumed). This leg re-derives the published receipt from its
    # own cells: control reproduces the engine, the verdict is recomputed from the
    # distribution, the aggregate is recomputable from its finals. Read-only JSON, ~0.1s;
    # the 90-second re-derivation runs with `run` in its own round.
    # r1652: the reference face had the same hole as the ladder below -- its gate re-derived
    # its own rows and never asked whether the panel it priced was still the panel on disk
    # (it answered on the 2026-11-06 panel while the ticket ran to 11-13). It records the
    # input set it priced, so the probe may pay this ~90s reprice on its own.
    ("late_sheet_price", ["python", "scripts/etf_book_late_sheet_price.py", "--check"],
     ["python", "scripts/etf_book_late_sheet_price.py", "run"]),
    # r1482: the desk's own question is not "what does lateness cost" but "today or
    # tomorrow". That answer is the trim's price added to a wait that can be several bars,
    # so this leg re-derives the k-bar ladder receipt: every rung's additivity flag follows
    # its own residual, the decision re-derives from the table it published, and the k=1
    # rung must still equal the published one-sheet face (two faces, one number). Read-only
    # JSON (~0.1s); the few-minute ladder runs with `run` in its own round.
    # r1652: that read-only gate had no staleness leg at all -- it compared the face with
    # its own ladder and with the two receipts' *decisions*, so it kept saying OK while the
    # cut receipt ran to 11-13 and the ladder it quotes stayed on 11-06: the desk's one
    # actionable answer ("do it today or wait k bars") was a week old and nothing could pay
    # a refresh (a check with no reachable producer, r1471 family). `check` now records the
    # bar AND the bytes of both receipts it priced and says STALE (rc2) when they move, so
    # the probe may pay this reprice on its own.
    ("do_or_wait", ["python", "scripts/etf_book_do_or_wait.py", "--check"],
     ["python", "scripts/etf_book_do_or_wait.py", "run"]),
    # r1484: 60.7% of this book is a cash leg that matures every bar -- keeping it alive
    # is ~242 orders a year. The one-ETF alternative had never been priced on the same
    # window and principal; this leg re-derives the published gap, its per-year range, the
    # refusal to price a face-value ticker, and the repo arm's reproduction of the
    # published GC001 net. Read-only JSON (~0.2s); the panel run is a round's own `run`.
    # r1917: same split as vt_ladder/vt_phases (r1613) -- "the panel run lives in its own
    # round" had no owner, and this face was 20 days old while its check stayed green because
    # a receipt always re-derives from itself (r1594). `run` here is 2s when the cash ladder
    # has not moved; it writes the receipt the check then grades.
    ("cash_vehicle_write", ["python", "scripts/etf_book_cash_vehicle.py", "run"]),
    ("cash_vehicle", ["python", "scripts/etf_book_cash_vehicle.py", "check"]),
    # r1486: the supply line is empty because every judged book fails its own calendar,
    # and the 8% vol target was suspected of being the one knob between the ADMITing
    # bond-free book and the refused one. This leg re-derives the published ladder receipt
    # (7 rungs, one engine, one panel, the gates imported not copied) and refuses a receipt
    # whose rung verdicts or answer word no longer follow from its own rows. Read-only JSON
    # (~0.2s); the 2-minute repricing runs with `run` in its own round.
    # r1613: "in its own round" was never anyone's job -- the face sat on 2026-11-10 for
    # three days while this check stayed green, because a receipt always re-derives from
    # itself (r1594). `refresh` owns the job now: 11s no-op when the panel has not moved,
    # a full repricing when it has. It runs before the check leg, which then grades the
    # receipt the refresh just left behind.
    ("vt_ladder", ["python", "scripts/etf_book_vt_ladder.py", "refresh"]),
    ("vt_ladder_check", ["python", "scripts/etf_book_vt_ladder.py", "check"]),
    # r1614: the ladder's answer is one calendar's answer. Four decision phases through
    # the production engine decide whether a rung can be adopted at all -- and the same
    # reader/writer split applies (r1594/r1471): `refresh` reprices only when the panel
    # moved past the receipt's own evidence_cutoff, `check` grades what it left behind.
    ("vt_phases", ["python", "scripts/etf_book_vt_phases.py", "refresh"]),
    ("vt_phases_check", ["python", "scripts/etf_book_vt_phases.py", "check"]),
    # r1447: the horizontal question above ("is the running weight the graded rule's
    # weight") has a vertical twin -- DEFAULT_BETA is a literal, so the weight is
    # k = target/beta and the target could have been any point on a ladder. This leg
    # re-derives the published ladder receipt (9 targets, one engine, one panel) and
    # refuses a receipt whose verdict no longer follows from its own rows. `--check`
    # (0.2s, published JSON only); the 2.5-minute repricing runs with `run` in its round.
    # r1920: no round owned that job, so the ladder could sit on an old panel while its own
    # check stayed green (r1594/r1850). `refresh` is the owner: ~8s no-op when the panel has
    # not moved, the repricing only when it has.
    ("weight_provenance_write",
     ["python", "scripts/etf_book_weight_provenance.py", "refresh"]),
    ("weight_provenance",
     ["python", "scripts/etf_book_weight_provenance.py", "--check"]),
    # r1428: "refused" with no horizon is an observation, not a plan. This leg re-checks
    # the published ETA face (identity against the phase gate's phase 0, so a drifted
    # repricing turns the leg red instead of silently promising a date). Read-only JSON,
    # milliseconds; the expensive repricing runs only with `run` in its own round.
    # r1917: "the expensive repricing runs only with `run` in its own round" -- but no round
    # ever ran it: the face was 13 days old and this check kept passing on it, because the
    # identity it verifies is with the phase gate's phase 0, and a drifted gate turns the
    # check RED while a frozen one leaves it green (r1594 family). The writer is paid here
    # (68s) and the check grades what it left behind; the ETA is the horizon the refusal
    # sentence has to carry, so a two-week-old date is a wrong answer, not a stale option.
    ("admission_eta_write", ["python", "scripts/etf_book_admission_eta.py", "run"]),
    ("admission_eta", ["python", "scripts/etf_book_admission_eta.py", "check"]),
    # r1429: the two certified rulers disagree on the held book, so "use the trusted ruler"
    # silently became a choice. This leg re-derives the fixture election and the witness
    # reading from the published face -- if a ruler or a fixture verdict moves, the leg goes
    # red instead of leaving a stated choice on disk describing an older table. Read-only
    # JSON, ~0.1s.
    # r1917: the witness reading ("do the two certified rulers agree on the HELD book") was
    # 13.5 days old -- the election it answers reads the book's own year table, which moves
    # every bar. The bare invocation is the writer (1.3s, no flags, no panel repricing) and
    # the check below re-derives the election from the face it just wrote.
    ("ruler_election_write", ["python", "scripts/etf_book_admission_ruler_election.py"]),
    ("ruler_election", ["python", "scripts/etf_book_admission_ruler_election.py", "check"]),
    # r1431: r1429's election named a ruler, but nothing was switched: replacing a gate's
    # refusal reason is an admission-rule change and needs its own round. This leg re-derives
    # the adoption verdict FROM the receipt's own five conditions and re-checks the year-table
    # identity against the published calibers, so a hand-edited verdict or a drifted series
    # turns red instead of leaving "the reason may be switched" on disk describing older data.
    # r1921: only `check` was on the chain, so the adoption receipt sat 327.7h old while its
    # own five conditions re-derived perfectly from its own rows. The writer is 1.2s and
    # self-gating (it re-prices the year table only when the calibers moved), so it runs
    # unconditionally ahead of the check that reads it.
    ("refusal_caliber_adoption_write",
     ["python", "scripts/etf_book_admission_refusal_caliber_adoption.py", "run"]),
    ("refusal_caliber_adoption",
     ["python", "scripts/etf_book_admission_refusal_caliber_adoption.py", "check"]),
    # r1433: four rounds went into the RULER that refuses the book and none into the dial the
    # desk actually owns. The vol target was the obvious candidate ("make the book steadier and
    # it stops earning its money too early"), so the sweep was run and published instead of
    # assumed: six scalings x the frozen phase set x both trusted rulers, every arm refused.
    # This leg re-derives each arm word and the scale-invariance deltas FROM THE PUBLISHED
    # CELLS (JSON read, no repricing), so a stale sweep cannot keep claiming it was run and a
    # hand-typed verdict cannot pass.
    # r1626: the refresh arm was the missing half -- those cells are re-derived from the face
    # itself, so it was green on any panel and nothing ever paid the sweep to move off
    # 2026-11-08. The face now carries a panel stamp and says rc2/`stale` when the panel
    # moved, which is the only wording this arm rebuilds on.
    ("vol_target_gate", ["python", "scripts/etf_book_vol_target_gate.py", "check"],
     ["python", "scripts/etf_book_vol_target_gate.py", "run"]),
# r1475: r1473 priced the window/universe split of the floor (6.72pp) and left the
    # question open -- is the 306-bar beta a phase of this calendar or a moved level. This
    # leg re-derives that ruling from the published path: the bootstrap spread, the tail
    # percentile, the drift t, and the band k travels when the SAME rule's window is slid
    # through the history. It refuses a receipt whose verdict contradicts its own flags
    # (a PHASE word on a tail reading, an UNDECIDABLE on a resolvable difference) and one
    # whose two reciprocal k gaps disagree (0.1s, JSON reads, no repricing).
    # r1921: and it re-derives itself. The check re-derives the flags from the receipt's
    # own rows, so a receipt priced on 2026-11-06 re-derived perfectly while the panel
    # ran to 2026-11-20 (r1322/r1850 class: self-consistency is not freshness). The
    # writer is behind a panel-clock no-op gate -- 9.7s when the panel has not moved,
    # 49.5s when it has.
    ("beta_paths_write",
     ["python", "scripts/etf_book_beta_paths.py", "refresh"]),
    ("beta_paths",
     ["python", "scripts/etf_book_beta_paths.py", "check"]),
    # r1477: beta_paths measured that the ruler carries 10.4pp of its own k-noise, so the
    # window that signs the floor is now pinned and the band is a fixed multiple of that
    # measured noise. This leg refuses a receipt whose band has no measured noise behind
    # it, whose zones are unordered, or whose lens was not the window the noise was
    # measured on; it also refuses a cap verdict that contradicts its own two arms (0.1s,
    # JSON reads, no repricing).
    # r1921: same writer gap, same gate -- the band is frozen but the measured noise and
    # the cap verdict are not, so the face was describing a 2026-11-06 book from a
    # 2026-11-20 panel. 9.5s no-op, 43.1s when it must actually re-price.
    ("sizing_prereg_write",
     ["python", "scripts/etf_book_sizing_prereg.py", "refresh"]),
    ("sizing_prereg",
     ["python", "scripts/etf_book_sizing_prereg.py", "check"]),
    # r1331: E196 answers the question E190 left open -- whether the month the
    # ladder-drop verdict rests on is knowable in advance. It is a ~1s JSON read of
    # the E186 month table (no panel, no network, no engine), and it belongs on the
    # chain rather than in a session's memory because a face nobody re-derives is the
    # r1290 class: the reading stays on disk describing a table that may have moved.
    # It pins the reading, not the upstream -- the WHERE face it reads is itself a
    # session artefact, and the leg says so instead of implying a fresh measurement.
    ("ladderdropcarrier", ["python", "scripts/e39_panel_census.py",
                            "tilt3ladderdropcarrier"]),
    # r1332: E196 could only name the month; it could not say whether the calendar
    # label is a market mechanism or just this family's naming. E198 tests the same
    # window on a panel the family never touched -- 17 declared ETFs against the
    # benchmark, same statistic, three window definitions. It reads local daily CSVs
    # only (no network, no engine) and is idempotent, so it rides the chain: a
    # negative verdict that is never re-derived is exactly the r1290 class.
    ("reviewwindowcross", ["python", "scripts/e39_panel_census.py",
                           "reviewwindowcross"]),
    # r1332: MSG-20261029-0510-bma found knowledge/METHODOLOGY_ASSETS.md at origin
    # holding only 66 lines (E195+E196) -- a writer published a file built from a
    # stale local copy and ate every earlier card, and unlike the attrition ledgers
    # this append-only face had no tripwire. This leg is that tripwire: it fails when
    # a card committed at HEAD is missing from the tree, or when a NEW duplicate
    # number appears; it only warns on the pre-existing disorder of the union-restored
    # history (7 descents / 11 dupes) because a permanently red gate gets "fixed" by
    # loosening the assertion (r1135). ~0.2s, git read only.
    ("card_ledger_guard", ["python", "Tools/card_ledger_guard.py", "check"]),
    # r1333: E198's verdict is a NEGATIVE, and a negative is only informative if the
    # test could have produced a positive. This leg republishes the detection floor
    # (minimum window/outside |gap| ratio at 80% power, from the EXACT permutation sd)
    # beside the observed ratio on the same rows, so the chain carries "this test was
    # blind below X" next to the "not found" it defends. ~4s, reads the same 20 daily
    # CSVs and never loads a panel.
    ("reviewwindowfloor", ["python", "scripts/e39_panel_census.py",
                           "reviewwindowfloor"]),
    # r1497: the 11-10 live-book page admits in its own words that it cannot say whether
    # today's premium is high -- 159501/513100/159577 had fewer than 2 usable observations
    # on the price/NAV ruler. This leg re-derives every leg's percentile verdict, its
    # distribution and its lag ladder FROM the published history CSV and the face's own
    # NAV stamps, so a restated NAV or a hand-typed answer word turns the leg red instead
    # of leaving "第99%" on disk describing an older series. ~0.6s, reads published JSON +
    # CSV only; the NAV re-pull (22s, 5 funds) runs with `run` in its own round.
    ("premium_percentile",
     ["python", "scripts/etf_book_premium_percentile.py", "check"]),
    # r1498: r1497 asked "why is it high" and proposed the subscription-status column --
    # there is none (nav_history carries date,nav only). This leg re-derives the substituted
    # question from the panels: is today's premium a standing level, an oscillation, or a
    # NAV-stamp convention? Every verdict word, share-positive, median and lag spread is
    # recomputed off premium_history.csv, so a hand-typed answer word goes red. ~0.3s.
    # r1561: same "check with no producer" defect r1559 fixed twice above -- the face was
    # rebuilt only when a human ran it, so the first cycle after every update_fund_premium
    # (15:30) compared a stale face against the grown CSV. `run` = build(fetch=False):
    # local panels only, no network, so it can sit in the chain.
    ("premium_persistence_write",
     ["python", "scripts/etf_book_premium_persistence.py", "run"]),
    ("premium_persistence",
     ["python", "scripts/etf_book_premium_persistence.py", "check"]),
    # r1500: the two rulers above answer "how high" and "is it real". Neither answers the
    # question the person placing the order has: what happened to the PRICE after this fund
    # sat in this bucket of its own history? This leg recomputes the causal percentile, the
    # forward 5/20-session price returns, every bucket mean/t and the derived verdict word
    # from premium_history.csv, so a re-labelled bucket or a hand-typed verdict goes red.
    # ~0.2s; the money column reads results/etf_book_order/latest.json.
    # r1561: this leg was the day's only real red -- published 20:03, premium_history.csv
    # grown 20:24, so `check` recomputed 1,268 observations against a 1,266-row face and
    # reported 28 failures (4 legs "missing", 24 bucket counts off by one or two). Nothing
    # in the chain wrote the face, so the same red would return after every 15:30 snapshot.
    # `run` is a ~1s pure-CSV re-derive (no network): writer immediately before checker.
    ("premium_forward_write",
     ["python", "scripts/etf_book_premium_forward.py", "run"]),
    ("premium_forward",
     ["python", "scripts/etf_book_premium_forward.py", "check"]),
    # r1546: the r1498 comment above says there is no subscription-status column. That is
    # true of the CACHE and false of the SOURCE -- EM fund_etf_fund_info_em returns 申购状态
    # and 赎回状态, and etf_book_premium_percentile.load_nav keeps two of six columns. This
    # leg re-derives the channel census (every word present in coverage, the two states'
    # premium medians, and whether any session ever showed an OPEN primary subscription --
    # the one reading that would falsify the 限购 story) from the published face's own
    # numbers, so a hand-typed verdict word goes red. ~0.2s, published JSON only; the
    # 5-fund status re-pull (~20s) runs with `run` in its own round.
    # r1618: the paragraph above says the re-pull "runs with `run` in its own round" -- and
    # no round ever had one, so this face was carried by hand-runs while its check went
    # green every round (r1594/r1471 family: consumer leg green != producer exists). The
    # writer leg below asks the face's own guard, which is cheap and network-free when
    # nothing it prices has moved: a NAV stamp lands after the price bar by construction,
    # so "status cache reaches the ticket session" would refetch five funds every round to
    # learn nothing. It refetches only when a price leg, a NAV stamp, or a status row moved.
    ("premium_subscription_write",
     ["python", "scripts/etf_book_premium_subscription.py", "run", "--if-stale"]),
    ("premium_subscription",
     ["python", "scripts/etf_book_premium_subscription.py", "check"]),
    # r1792: "who reads this face?" used to be answered from memory, one path at a time,
    # so it was only ever answered for the face under discussion. This leg answers it for
    # the whole results/ tree (10.6s, no network) and tiers run receipts / dated snapshots
    # / scratch apart, so the orphan count is a count of faces and not of run logs.
    ("face_consumer_census", ["python", "scripts/face_consumer_census.py", "run"]),
    # r1792's census named the first face nobody had read: fifteen studies in
    # results/e33_ladder_baseline/ that answer "does a plain five-fund ladder beat 510300".
    # This leg re-states them in one page every round so the answer (and the hindsight
    # share inside it) is read, and so the table cannot drift away from the studies.
    ("e33_ladder_census", ["python", "scripts/e33_ladder_census.py", "run"]),
    # r1794: every published ticket quotes a weight, and the smallest account question had
    # never been asked. This leg re-runs the whole-lot book at six account sizes and pins
    # them against the engine's own caliber, so the two numbers cannot drift apart.
    ("etf_book_lot_ladder", ["python", "scripts/etf_book_lot_ladder.py", "run"]),
    # r1795: the engine's one-day caliber bulge (decision at close d, new book accruing
    # from d's open) is now a switch -- entry_lag, default 0 keeps every published face
    # bit-identical -- and this leg re-prices the eighteen cells on both calibers so the
    # corrected excess cannot silently drift away from the printed one.
    ("etf_book_entry_lag", ["python", "scripts/etf_book_entry_lag.py", "run"]),
    # r1796: the same engine prices the production candidate (nobond_vt08, the book the
    # year gate admitted), so its headline was quoted on the same one-day bulge and nobody
    # had ever read it the other way. This leg re-prices all three arms on both calibers so
    # the penalty stays attached to the published number instead of living in a research
    # note; the printed keys are untouched, so no downstream reading moves.
    ("etf_nobond_vt", ["python", "scripts/etf_nobond_vt.py"]),
    # r2174: the ticketed version of that same book had no driver at all -- the writer
    # existed, no leg ever ran it, and by this round its five names were six days old
    # (it printed 562550/159307 where the book now holds 562060/513690). A ticket without
    # a driver rots silently: the book rotates and nothing re-prices the lots. check is a
    # stat against the parent's stamp plus one page comparison (~0.05s); a rotated book
    # says STALE so this leg pays for `run` (~1s, zero network).
    ("etf_nobond_ticket",
     ["python", "scripts/etf_book_nobond_ticket.py", "check"],
     ["python", "scripts/etf_book_nobond_ticket.py", "run"]),
    # r2335: r2334 priced the reader's own stop-loss on this book's frozen path and published
    # it with no chain leg -- the r1282 orphan class from birth: the face would keep quoting
    # one bar's path while the book reprices on every panel advance. It reads etf_nobond_vt's
    # published cagr as its control, so it sits after that writer. check is a face-only
    # recompute (~0.1s, no panel, no network); a moved upstream prints STALE and pays for
    # `run` (both calibers rebuilt through the production engine, ~2 min, no network).
    ("holder_patience",
     ["python", "scripts/etf_book_holder_patience.py", "check"],
     ["python", "scripts/etf_book_holder_patience.py", "run"]),
    # r2337: r2336 answered "does the hold-don't-stop verdict flip on the pre-2020 path" and
    # published it with no chain leg -- the same r1282 orphan class r2335 had just closed for
    # its sibling. It quotes two published numbers (pre_vt08 from etf_book_pre2020_vt_arms and
    # nobond_vt08's cagr as its post-window control), so it sits after both writers. check is a
    # face-only recompute (~1.5s, no panel, no network); a moved upstream prints STALE and pays
    # ~60s for `run` (both windows rebuilt through the production engine, still no network).
    ("holder_patience_pre2020",
     ["python", "scripts/etf_book_holder_patience_pre2020.py", "check"],
     ["python", "scripts/etf_book_holder_patience_pre2020.py", "run"]),
    # r2776: r2775 priced the liquidity gate (2,000万 -> 500万) and closed the universe axis,
    # and published it with no driver at all -- the r1282 orphan class: the verdict would keep
    # quoting one panel while the book reprices. It reads etf_nobond_vt's published
    # entry_lag1 cagr as its reproduction gate, so it sits after that writer. check is a
    # face-only recompute (~0.3s, no panel, no network); a moved baseline prints STALE and
    # pays ~170s for `run` (both arms through the production engine, still no network).
    ("etf_book_liquidity_gate_width",
     ["python", "scripts/etf_book_liquidity_gate_width.py", "check"],
     ["python", "scripts/etf_book_liquidity_gate_width.py", "run"]),
    # r2174: the blend face printed a split and a minimum wallet, but no order list -- and
    # its printed minimum (86,167) is one yuan short: at that wallet the CB sleeve budgets
    # 25,850.10 against a 25,850.20 lot rung and silently drops a name. This leg prices one
    # wallet across both books (imports both tickets' own lot arithmetic), so the split
    # cannot be quoted without the lots that go with it. It must run AFTER both tickets and
    # after the blend; check is three stat calls (~0.05s), run ~1s zero network.
    ("paired_book_ticket",
     ["python", "scripts/paired_book_ticket.py", "check"],
     ["python", "scripts/paired_book_ticket.py", "run"]),
    # r2160: moved here from its r1462 position (see the note left there). This face's
    # control arm reproduces the published book, so it must be read AFTER the leg that
    # prices that book on this round's bar -- otherwise one panel advance turns the
    # control into a false red. `refresh` is a 11.4s no-op when the panel has not moved.
    ("rebal_adoption_write",
     ["python", "scripts/etf_book_rebal_adoption.py", "refresh"]),
    ("rebal_adoption",
     ["python", "scripts/etf_book_rebal_adoption.py", "check"]),
    # r1841: the vote face answered "would the advisory rule admit seven readings?" and
    # the seven were then read as seven things. Five of them live inside ONE knob face
    # and one pair is the same two numbers under two different names, so a supply list
    # built from that count would hold one arm twice and read a parameter sweep as a
    # family. This leg keeps the census of what those rows describe (rows / distinct
    # things / faces) attached to the vote and re-derives it every round, so the number
    # cannot live only in the round that noticed it.  r2091 gives that re-derivation the
    # two-state contract: the census records the sha256 of the vote bytes it counted, so
    # moved bytes say STALE (this leg pays one run) while identical bytes with a different
    # census say CHECK_FAILED (a defect a re-run would only hide).
    ("etf_book_promotion_provenance",
     ["python", "scripts/etf_book_promotion_provenance.py", "--check"],
     ["python", "scripts/etf_book_promotion_provenance.py", "run"]),
    # r1994: W20's screen/judge/intake ran for the first time in 38 days (the pipeline
    # stopped after `grammar` on 2026-10-15 and both dead pointers r1992 named were its
    # missing faces), and it exposed a funnel defect worth a permanent reader: the reform
    # gate's p-values are two-sided (`p = mean(|perms| >= |mu|)` in tl2._dual_nulls_w2)
    # and its composite is a batch-internal percentile, so a reliably-*losing* arm passes
    # FDR and ranks inside the batch. W20 is the first wave in W17..W21 with non-empty
    # `eligible_reform`, and both members carry negative sharpe (-1.2957 / -1.4119) yet
    # land on the paper-probation onboarding list. This leg re-derives the direction
    # readout for every wave with a reform face each round, so "how many admitted arms
    # are actually losing money" cannot live only in the round that noticed it.
    ("trial_labor_direction_audit",
     ["python", "scripts/trial_labor_direction_audit.py", "check"],
     ["python", "scripts/trial_labor_direction_audit.py", "run"]),
    # r2056: the defence-spell face (r2055) published "54.5% of bars are defensive,
    # 17 spells, today's spell is the longest on record" and then had no reader on this
    # chain -- so the headline could sit one panel generation behind while every page
    # that quoted it stayed green. Same two-state contract as r2091: moved panel bytes
    # say STALE (this leg pays one write), identical bytes with different spell numbers
    # say CHECK FAILED (a defect a re-run would only hide).
    ("etf_book_defense_spells",
     ["python", "scripts/etf_book_defense_spells.py", "check"],
     ["python", "scripts/etf_book_defense_spells.py", "write"]),
    # r2119: r2113/r2114 each published a face and each left it off this chain, so the two
    # faces behind today's capital window could sit one generation old while every page
    # quoting them stayed green -- and they did: when this leg first ran, the floor face's
    # own check said "STALE: input face(s) moved: capacity_edge, margin, open_capital",
    # i.e. it was quoting the 11-24 ADV line while the panel had already moved to 11-25.
    # Writers first (rent -> floor -> the face that divides the dial by the book).
    ("idx_fut_carry_rent_by_component",
     ["python", "scripts/idx_fut_carry_rent_by_component.py", "check"],
     ["python", "scripts/idx_fut_carry_rent_by_component.py", "run"]),
    ("idx_fut_carry_rebudget_floor",
     ["python", "scripts/idx_fut_carry_rebudget_floor.py", "check"],
     ["python", "scripts/idx_fut_carry_rebudget_floor.py", "run"]),
    ("carry_risk_dial_vs_book",
     ["python", "scripts/carry_risk_dial_vs_book.py", "check"],
     ["python", "scripts/carry_risk_dial_vs_book.py", "run"]),
    # r2155: the cadence regime-split face answered "start date or market segment" and then
    # had no reader, so it sat at 11-25 while the panel had already moved to 11-26 -- and the
    # half of its answer a reader can get wrong (one quarter counting the same book twice) had
    # no gate at all. The face now de-dups readings that agree to 1e-9 pp and names them in
    # `collapsed_*`; the cell-independence face (r2153) re-reads that published table, so the
    # writer runs first and the checker second.
    ("cadence_regime_split",
     ["python", "scripts/etf_book_cadence_regime_split.py", "check"],
     ["python", "scripts/etf_book_cadence_regime_split.py", "run"]),
    ("cadence_cell_independence",
     ["python", "scripts/etf_book_cadence_cell_independence.py", "check"],
     ["python", "scripts/etf_book_cadence_cell_independence.py", "run"]),
    # r2158: the yardstick nobody had asked. Every published bench arm is priced against a
    # 4.0% line (H1), against buy-and-hold on its own basket (r2151), or against itself after
    # size normalisation (r2152) -- none of which is what a CNY account can do instead: lend
    # overnight on GC001. The face reads the arms' own panels and the repo tape, so it must be
    # rewritten whenever either moves; check re-derives both (~60s, offline).
    ("bench_cash_yardstick",
     ["python", "scripts/bench_cash_yardstick.py", "--check"],
     ["python", "scripts/bench_cash_yardstick.py"]),
    # r2158: r2157 published the census-headline-vs-arms probe straight to results/ with no
    # chain leg, and by the next morning it was already answering with yesterday's digests
    # (`STALE inputs moved` on a 0s check). Its check is a digest compare, so a check/run pair
    # costs nothing on a settled face and keeps the probe advancing with the bench panels it
    # reads (r1282 orphan class, caught one round later).
    ("bench_census_arm_contradiction",
     ["python", "scripts/bench_census_arm_contradiction.py", "--check"],
     ["python", "scripts/bench_census_arm_contradiction.py"]),
    # r2161: r2160 closed the rebal_adoption face-lag debt and, on its way out, noticed two
    # downstream readers had no leg here at all (r1282 orphan class): when the panel moved the
    # chain rewrote both faces they read, while these two kept quoting the previous bar -- and
    # the only warning was a red smoke leg that looked like the readers had gone wrong. Both
    # checks already speak STALE for a missing face / moved input panel (so `run` is paid only
    # when the probe asks), and both writers read the same results/*.json panels upstream of
    # this point, hence the placement at the tail.
    ("cadence_comparable",
     ["python", "scripts/etf_book_cadence_comparable.py", "check"],
     ["python", "scripts/etf_book_cadence_comparable.py", "run"]),
    ("cadence_start_dates",
     ["python", "scripts/etf_book_cadence_start_dates.py", "check"],
     ["python", "scripts/etf_book_cadence_start_dates.py", "run"]),
    # r2202: two faces were published on 2026-11-27/28 with no leg anywhere -- and one of
    # them was not even in git (the holdout imports `three_book_wallet` as a module, so a
    # fresh clone would hit ImportError while this chain reported green). The r2122 fleet
    # leg only sees scripts a leg *names*, which is exactly why an unwired face can sit
    # orphaned indefinitely (r1282 class). Both checks already speak STALE for a missing
    # face or a moved upstream stamp, so `run` is paid only when the probe asks; the
    # holdout's own check also holds it to the parent's published mix and it reads the
    # parent face, hence the parent goes first.
    ("three_book_wallet",
     ["python", "scripts/three_book_wallet.py", "check"],
     ["python", "scripts/three_book_wallet.py"]),
    ("three_book_wallet_holdout",
     ["python", "scripts/three_book_wallet_holdout.py", "check"],
     ["python", "scripts/three_book_wallet_holdout.py"]),
    # r2822: the r2613 tape face fell into the very hole r2202 describes -- published,
    # smoke-covered, and with no leg anywhere. Its check printed STALE_PANEL and exited 0,
    # so even a declared refresh would never be paid (r2766): measured this round, the
    # face was priced on 2026-12-07 while the books ran to 12-11. The exit code is fixed
    # at the birth station (STALE now rc2, pinned by selftest leg 11); this leg is the
    # payer -- check ~54s (it re-derives the books), run ~54s, both local.
    ("three_book_size_tape",
     ["python", "scripts/three_book_size_tape.py", "check"],
     ["python", "scripts/three_book_size_tape.py", "run"]),
    # r2823: the tape's consumer had the identical hole one day later -- smoke-covered, no
    # leg anywhere, and its check printed STALE_PANEL and exited 0 (measured this round:
    # face 2026-12-08 vs live 2026-12-11, rc=0 in 59.9s), so nothing could pay it. Exit
    # code fixed at the birth station (STALE now rc2, pinned by selftest leg 13); this leg
    # is the payer. It calls three_book_size_tape's own weights/tape_stats (no second
    # implementation of the ruler), so it must sit after the tape. check ~60s, run ~60s.
    ("three_book_size_units",
     ["python", "scripts/three_book_size_units.py", "check"],
     ["python", "scripts/three_book_size_units.py", "run"]),
    # r2202 (same family, second half): the ladder and the knob had legs neither -- they
    # were committed but reachable only by a person who already knew their names. Both
    # checks speak STALE for a moved parent; the knob's did not until this round (its
    # drift loop was `for rel, stamp in ...: pass`, so a knob left behind by a rebuilt
    # parent answered green forever -- the r1850 "a check that only recomputes itself"
    # shape). Knob goes after the parent because its 8% arm reconciles against it.
    ("three_book_wallet_ladder",
     ["python", "scripts/three_book_wallet_ladder.py", "check"],
     ["python", "scripts/three_book_wallet_ladder.py", "run"]),
    ("three_book_wallet_target_knob",
     ["python", "scripts/three_book_wallet_target_knob.py", "check"],
     ["python", "scripts/three_book_wallet_target_knob.py", "run"]),
    # r2204: the ride. The family printed a point estimate (6.51%/yr, Sharpe 1.060) and no
    # path; this leg keeps the path from going stale behind it. Its check speaks STALE on a
    # moved upstream *and* refuses to publish unless the wallet arm reproduces the parent's
    # own best_inside_gate to 5e-6 -- so a parent rebuilt on a new bar turns this red until
    # it is re-read, which is the point. Distinct name from `three_book_wallet` because the
    # chain matches legs by name prefix.
    ("three_book_wallet_ride",
     ["python", "scripts/three_book_wallet_ride.py", "check"],
     ["python", "scripts/three_book_wallet_ride.py", "run"]),
    # r2205: the CEO page now prints section ⑩c from the ride face, but the page leg runs
    # ~950 legs earlier in this table, so the rebuild above leaves the reader's page one
    # generation behind and only its stamp says so (r1781). This probe closes the loop with
    # one cheap question -- is the ride face newer than the page that quotes it? -- and pays
    # for the rebuild the same round it happens. Its check speaks STALE (rc3) on drift, so
    # run_leg heals; a page that is already current costs a stat() and nothing else.
    ("ceo_page_wallet_ride",
     ["python", "Tools/probe_ceo_page_wallet_ride.py", "check"],
     ["python", "Tools/probe_ceo_page_wallet_ride.py", "run"]),
    # r2203: three faces that were published and never wired. The first two are exactly the
    # pair the carrier debt kept listing round after round (r2197 / r2199); the third is the
    # gate that would have caught r2202 by itself instead of by accident. import_git_coverage
    # reads only git + disk (check/run ~40s, dominated by ast.parse of 2.9k files; no panel,
    # no network), so unlike the two before it, its leg never waits on an upstream face.
    ("etf_book_bond_bear_stress",
     ["python", "scripts/etf_book_bond_bear_stress.py", "check"],
     ["python", "scripts/etf_book_bond_bear_stress.py"]),
    ("etf_book_leverage_budget",
     ["python", "scripts/etf_book_leverage_budget.py", "check"],
     ["python", "scripts/etf_book_leverage_budget.py"]),
    ("import_git_coverage",
     ["python", "scripts/import_git_coverage.py", "check"],
     ["python", "scripts/import_git_coverage.py", "run"]),
    # r2332: r2331 changed the panel boundary and could only promise that "faces with their
    # own parity legs will name themselves on the next check". That is a promise, not a
    # measurement, and nobody had ever asked the family at once. This leg asks: 199 committed
    # scripts import the panel builder, 81 of them expose a cheap `check`, and the face prints
    # what each one says -- stale / ok / failed-without-a-drift-word / too slow to answer.
    # The probe is the face's own check (~0.2s); the writer costs ~100s (81 subprocesses, no
    # network, no panel build) and only runs when the census no longer describes the tree.
    ("panel_consumer_staleness",
     ["python", "scripts/panel_consumer_staleness.py", "check"],
     ["python", "scripts/panel_consumer_staleness.py", "run"]),
    # r2668: the nav-dating producer now lives at the premium block above (it used to sit
    # here); premium_choice re-derives its denominator-date evidence from that face, so the
    # writer has to run before the reader in the same pass.
    # r2224: the one obstacle the answer book keeps naming. r2221 taught it to print
    # "脸级判词" and r2223 put that line on the CEO page; the reader's next question is
    # what clearing it would cost. This face prices it from numbers the evidence faces
    # already publish (mde_pp vs target_edge_pp, arms that passed, the contradiction
    # face), so the answer book can quote a price instead of leaving the reader to
    # decide whether to burn again. Runs BEFORE the book: the book reads it.
    ("bench_face_verdict_cost",
     ["python", "scripts/bench_face_verdict_cost.py", "--verify"],
     ["python", "scripts/bench_face_verdict_cost.py"]),
    # r2220: the answer book. 31 cards (18 bank + 13 off-bank) already had verdicts in
    # results/bench_*.json, but nothing put them on one page -- so every later round had
    # to open them one by one to find out what had already been paid for, and the supply
    # block read "no open question" while the answers were never consumed anywhere. The
    # probe re-derives the whole book offline (~1s) and speaks STALE when an evidence
    # file or the bank moves, FAILED only when the same inputs stop reproducing the
    # printed numbers (r1850/r1934: the word is the contract that pays for the rebuild).
    # r2227: this leg used to sit here, BEFORE the two commodity legs whose faces the book
    # quotes -- so on the trip where either face rebuilt, the book (and the CEO page behind
    # it) printed the previous trip's line. Moved below them, keeping its reading order:
    # capacity -> capital -> book -> page.
    # r2222: the size of the commodity TSMOM pair -- the one line the answer book could only
    # print as "未测". Prices it from the contracts' own volume and open interest against the
    # card's own vol-target notional. Same contract as every face: --check speaks
    # OK/STALE/CHECK FAILED, so a moved contract panel pays for the rebuild (~1s) and a
    # broken arithmetic does not hide behind the word STALE.
    ("bench_cmdty_capacity",
     ["python", "scripts/bench_cmdty_capacity.py", "--check"],
     ["python", "scripts/bench_cmdty_capacity.py"]),
    # r2227: the other half of "今天卡在：证据与资本" for the same commodity pair. Same ruler
    # as the index-futures capital face (one lot's annualised vol / 8%), applied per leg, so
    # the answer book can print what the rule costs to hold instead of the word 资本. Sits
    # AFTER the capacity face it reads (weights + per-lot notionals) and BEFORE the book that
    # quotes it -- a book that runs first would quote last trip's capital line (r1907).
    ("bench_cmdty_open_capital",
     ["python", "scripts/bench_cmdty_open_capital.py", "--check"],
     ["python", "scripts/bench_cmdty_open_capital.py"]),
    # r2312: the commodity book's two decided-but-never-charged costs (impact curve +
    # margin funding) were priced by this face at 03:07 today and the answer book has
    # quoted its numbers since r2306 -- but nothing re-derived it, so a new futures bar
    # would leave the book printing yesterday's charges with every other leg green (the
    # r1282 orphan class). Its check now speaks STALE when the panel runs past the bar it
    # priced, so the rebuild is paid for exactly on the trip a bar lands.
    ("bench_cmdty_impact_funding",
     ["python", "scripts/bench_cmdty_impact_funding.py", "check"],
     ["python", "scripts/bench_cmdty_impact_funding.py", "run"]),
    ("bench_verdict_book",
     ["python", "scripts/bench_verdict_book.py", "--verify"],
     ["python", "scripts/bench_verdict_book.py"]),
    # r2314: the bank-supply face has a reader (`block_red_triage` counts its rows to
    # decide the supply red) but had no writer here, so it kept whatever state the last
    # manual run left behind -- the r1282 orphan shape.  Its --check is a selftest (green
    # by construction); --verify is the drift check that compares the published rows
    # against a fresh build of the bank+queue bytes and says STALE when they part.
    ("work_bank_supply_truth",
     ["python", "scripts/work_bank_supply_truth.py", "--verify"],
     ["python", "scripts/work_bank_supply_truth.py"]),
    # r2472: the book page runs at leg ~233, but sixteen of the faces it prints are produced
    # LATER in this trip (futures_sleeve, idle_cash, positions, premium_forward, ...), so on
    # every trip where a bar lands the page declares the new bar while those sections still
    # carry the previous one.  Same shape as the answer-book probe below, same fix: a probe
    # that walks the page's own quoted artifacts (68 of them on the 12-04 page) and compares
    # mtimes, paying one ~52s rebuild only when an input is newer.  The probe reads the page
    # JSON, so a rebuilt page cannot keep the next trip red (0.1s when fresh).
    ("book_page_inputs",
     ["python", "Tools/probe_book_page_inputs.py", "check"],
     ["python", "Tools/probe_book_page_inputs.py", "run"]),
    # r2223: the CEO page's ⑪ section quotes the answer book above, but the page leg runs
    # EARLIER in this chain -- so on the trip where the book (or the capacity face the book
    # quotes) actually rewrites, the page a reader opens still carries the previous book.
    # The fix is not a reorder (the book reads 33 result faces written all over the chain);
    # it is the r1907 shape: a probe that compares only mtimes, and pays a ~1.2s redraw
    # only when the book is newer than the page.  Absent book = "face missing" = repairable.
    # r2798: three research faces (r2787 / r2790 / r2792) went green without a
    # driver.  They sit before the page leg because the page now quotes the phase
    # band (r2766: a reader face must be positioned after its producer).
    ('etf_book_headline_phase_band',
     ['python', 'scripts/etf_book_headline_phase_band.py', 'check'],
     ['python', 'scripts/etf_book_headline_phase_band.py', 'run']),
    ('cb_dual_low_seasoning',
     ['python', 'scripts/cb_dual_low_seasoning.py', 'check'],
     ['python', 'scripts/cb_dual_low_seasoning.py', 'run']),
    ('etf_book_no_trade_band',
     ['python', 'scripts/etf_book_no_trade_band.py', 'check'],
     ['python', 'scripts/etf_book_no_trade_band.py', 'run']),
    ("ceo_page_answer_book",
     ["python", "scripts/ceo_live_usage.py", "check"],
     ["python", "scripts/ceo_live_usage.py"]),
    # r2322: two drawdown faces were published and neither had a driver -- the
    # r1282 orphan shape the r2321 closeout named as the next step. `horizon` must
    # run BEFORE `recovery_wait` because the wait face reproduces the stretch length
    # out of the horizon face (reproduction leg (c)); the wait face in turn speaks
    # STALE on its own panel anchor, so a landed bar pays for exactly one rebuild
    # (~60s build_arms + 2,000 bootstrap paths on each). Both checks are local and
    # cheap (wait ~1s, horizon re-reads its own face).
    ("etf_book_drawdown_horizon",
     ["python", "scripts/etf_book_drawdown_horizon.py", "check"],
     ["python", "scripts/etf_book_drawdown_horizon.py", "run"]),
    ("etf_book_recovery_wait",
     ["python", "scripts/etf_book_recovery_wait.py", "check"],
     ["python", "scripts/etf_book_recovery_wait.py", "run"]),
    # r2313: the vacuity probe (built r2312-c2) asks whether the answer book's published
    # negative controls actually reach their predicate. It reads BOTH the page and the
    # book, so it can only be judged after those two were settled above -- and it earned
    # its keep on its first chance: re-rendering the page today flipped its verdict
    # VACUOUS_AND_FIX_SPEAKS -> PUBLISHED_CONTROLS_SPEAK. Its check already speaks STALE
    # when a judgement moves since the face was written, so `run` is paid on exactly the
    # trip a verdict changes and nothing on a settled face (r1850 contract).
    ("smoke_negcontrol_vacuity",
     ["python", "scripts/smoke_negcontrol_vacuity.py", "check"],
     ["python", "scripts/smoke_negcontrol_vacuity.py", "run"]),
    # r2323: the monthly rotation was 4 weeks overdue because its input panel was
    # never rebuilt on this machine.  `divlowvol_rebalance_gap` prices that delay
    # (new list vs held list over the same bars).  Its check is a 1s content probe
    # (panel last bar + the picks' own sha16), so a settled face costs a glob; the
    # ~45s rebuild is paid only when a bar lands or a list is published.
    ("divlowvol_rebalance_gap",
     ["python", "scripts/divlowvol_rebalance_gap.py", "check"],
     ["python", "scripts/divlowvol_rebalance_gap.py", "run"]),
    # r2324: r2323's own next-pointer said the same hole would reopen on 2026-12-01 --
    # `data/cache/p1c_local` is materialised by hand (186s) and `materialize` treats
    # "meta present" as done, so new daily bars would leave the picks ranking old
    # prices while their as_of looked current.  `divlowvol_panel_freshness` answers
    # that from outside the cache (source's newest bar vs the panel's own cutoff);
    # its check is a JSON read plus one progress file (sub-second), so the 186s
    # rebuild is paid on exactly the trips where a bar actually landed.
    ("divlowvol_panel_freshness",
     ["python", "scripts/divlowvol_panel_freshness.py", "check"],
     ["python", "scripts/divlowvol_panel_freshness.py", "run"]),
    # r2365: the two attribution faces answer "which names paid" and "is that one bet?".
    # Both were published without a leg (r2364 printed to a page nobody re-derived), so
    # their pages could drift while their numbers stayed quoted. Each check is a face read
    # plus a marker diff (<1s); the ~100s book re-derive is paid only when the page block
    # no longer matches the face (the checks say STALE in that case, per r1850).
    ("etf_book_return_attribution",
     ["python", "scripts/etf_book_return_attribution.py", "check"],
     ["python", "scripts/etf_book_return_attribution.py", "run"]),
    ("etf_book_exposure_crowding",
     ["python", "scripts/etf_book_exposure_crowding.py", "check"],
     ["python", "scripts/etf_book_exposure_crowding.py", "run"]),
    # r2366: two faces were published in r2365 with no leg at all (r1282 orphan class):
    # the T+1 legality face and the input-pin census. Each check now asks a cheap
    # question first (one JSON read / one listing hash) and only pays its 50s / 175s
    # re-derivation when that answer moved; both say STALE on that branch, which is
    # the only word the chain pays for (r1850).
    ("limitup_broken_board_t1_legal",
     ["python", "scripts/limitup_broken_board_t1_legal.py", "check"],
     ["python", "scripts/limitup_broken_board_t1_legal.py", "write-page"]),
    ("face_input_pin_census",
     ["python", "scripts/face_input_pin_census.py", "check"],
     ["python", "scripts/face_input_pin_census.py", "run"]),
    # r2376: the two broken-board faces published in r2374/r2375 had no leg either, and their
    # `--check` re-measured the whole panel (85s / 288s) before comparing a page with a number
    # it had just recomputed -- so a 10-minute round could never ask, and both would have sat
    # on the 2026-12-01 bar forever (r1850 / r1935).  check now asks two outside questions
    # (collector's settled bar, and the sha of the rules that wrote the face) in 0.3-2.0s and
    # says STALE only when one of them moved; the price of a rebuild is paid on that word.
    ("limitup_broken_board_w2_tradable",
     ["python", "scripts/limitup_broken_board_w2_tradable.py", "--check"],
     ["python", "scripts/limitup_broken_board_w2_tradable.py", "--write"]),
    ("limitup_broken_board_w2_sellability",
     ["python", "scripts/limitup_broken_board_w2_sellability.py", "--check"],
     ["python", "scripts/limitup_broken_board_w2_sellability.py", "--write"]),
    # r2369: the rebalance-day/funding cell answered from WORK-BANK. Its check is 1.2s
    # (two JSON/CSV reads plus a page compare) and says STALE when either panel has walked
    # a whole further 20-bar period past the face, so the chain only pays the ~60s rebuild
    # when the answer actually moved.
    ("rebalance_day_funding",
     ["python", "scripts/rebalance_day_funding.py", "check"],
     ["python", "scripts/rebalance_day_funding.py", "run"]),
    # r2382: two faces that explain the IF/510300 sawtooth had been published but
    # never driven, so both would have gone stale silently the first time a bar
    # landed (r1282 orphan class). The attribution face's check is a re-read of
    # the pair's last bar; the orderable face recomputes its own verdict from the
    # published arithmetic, so a face whose verdict stops following its numbers
    # turns red instead of being re-derived on top of itself.
    ("idx_fut_sawtooth_basis_attribution",
     ["python", "scripts/idx_fut_sawtooth_basis_attribution.py", "--check"],
     ["python", "scripts/idx_fut_sawtooth_basis_attribution.py", "run"]),
    # The orderable face reads the same pair and adds the toll, the borrow and the
    # break-even; it runs after the attribution it is a child of.
    ("idx_fut_sawtooth_orderable",
     ["python", "scripts/idx_fut_sawtooth_orderable.py", "--check"],
     ["python", "scripts/idx_fut_sawtooth_orderable.py", "run"]),
    # r2402: four basis-timing faces (r2397/RESULT basket, r2399/RESULT control,
    # r2400/RESULT frames, r2401/RESULT cash) were published with no leg at all --
    # the r1282 orphan class, and the drift would only have been noticed by a human
    # opening the page.  They read the futures/repo panels this chain refreshes
    # earlier, so they sit at the tail.  Each `check` re-derives its own face and
    # compares it with the published one (1.3s / 2.0s / 1.3s / 5.3s measured
    # 2026-12-02 23:58), so a landed bar moves `evidence_cutoff` and prints STALE --
    # the only word the runner pays a rebuild for (r1850/r1935).  `basket` reads the
    # four contracts' common window, `control`/`frames`/`cash` read the published
    # paper book, so they all sit after the panels they consume and none of them
    # writes another's face.
    ("basis_timing_basket",
     ["python", "scripts/basis_timing_basket.py", "check"],
     ["python", "scripts/basis_timing_basket.py", "run"]),
    ("basis_timing_control",
     ["python", "scripts/basis_timing_control.py", "check"],
     ["python", "scripts/basis_timing_control.py", "run"]),
    ("basis_timing_frames",
     ["python", "scripts/basis_timing_frames.py", "check"],
     ["python", "scripts/basis_timing_frames.py", "run"]),
    ("basis_timing_cash",
     ["python", "scripts/paper_basis_timing_cash.py", "check"],
     ["python", "scripts/paper_basis_timing_cash.py", "run"]),
    # r2427: the one book the firm actually quotes as money -- the no-bond sleeve at
    # an 8% vol target -- had its curve published on 15:52 yesterday, with a --check
    # that nothing ever ran and a doc naming a flag argparse refused. Two r1282-class
    # orphans in one file: a face whose stated gate could not execute, and a chain
    # that never asked. The check is cheap (no engine, no panel -- it re-derives the
    # published stats from the published curve), it speaks STALE only when the arm
    # row it compares against moved (results/etf_nobond_vt.json, its own leg), and it
    # keeps INCONSISTENT red because that one means the curve disagrees with itself.
    ("etf_book_nobond_vt08_curve",
     ["python", "scripts/etf_book_curve_publish.py", "--check"],
     ["python", "scripts/etf_book_curve_publish.py", "run"]),
    # r2455: the weekday-overnight face answered a question a holder asks every week
    # ("is Thursday->Friday the night I should skip?") and said NO_EDGE on the full
    # pool -- but nothing on the chain ever read it, so it was free to sit on an old
    # bar. Wiring it exposed that its own evidence_cutoff was the newest date in ONE
    # weekday bucket (Tuesday sessions) rather than the panel it walked, so the face
    # understated its own coverage by up to four sessions: an outside reader comparing
    # it to the panel would have called it stale forever and paid a rebuild each pass
    # (the r1345 trap). Cutoff now spans every bucket; the check reads the panel's date
    # axis from file tails (~0.2s, nothing recomputed) and says STALE only when the
    # panel is genuinely ahead AND the bar has landed -- a half-landed bar would make
    # the rebuild bake a partial session in and look fresh afterwards (r2396).
    # selftest 7/7 drives all three answers plus check() end to end.
    ("etf_weekday_overnight",
     ["python", "scripts/etf_weekday_overnight.py", "check"],
     ["python", "scripts/etf_weekday_overnight.py", "run"]),
    # r2457: the follow-up cell the parent face queued for itself. The parent ranks its
    # tier by whole-window mean turnover (future in hand) and only DIAGNOSES it; this
    # cell ranks by trailing 60-session ADV and decides, under its own prereg
    # (research/PREREG-20261204-ETF-TOP200-OVERNIGHT.md, sha recorded in the face).
    # 15.4s for a full rebuild; check re-derives the frozen predicate and the year counts
    # from the face itself, so a hand edit to a verdict goes red rather than green.
    ("etf_top200_overnight_cell",
     ["python", "scripts/etf_top200_overnight_cell.py", "check"],
     ["python", "scripts/etf_top200_overnight_cell.py", "run"]),
    # r2458: the parent cell charged a flat 3.0 bp that the repo assumed, not one it
    # measured. This leg re-prices the same Thursday-night gap with the Corwin-Schultz
    # half-spread the tape actually quotes (20.62 bp round trip, lagged one bar) and
    # closes the direction: net -6.37 pp/yr, so the cell reads NO_EDGE_CLOSED.
    # 21.4s for a full rebuild; check re-derives net from mean_bp/cost and the frozen
    # predicate from the face itself.
    ("etf_top200_overnight_cost_leg",
     ["python", "scripts/etf_top200_overnight_cost_leg.py", "check"],
     ["python", "scripts/etf_top200_overnight_cost_leg.py", "run"]),
    # r2459: the cost leg above can only say INDETERMINATE because Corwin-Schultz on a
    # daily bar reads the day's range, not the bid-ask (11.65 bp on 510300 whose tick is
    # 2.42 bp). This leg calibrates the daily reading against a minute-resolution bracket
    # (tick floor / 1-minute range ceiling) on the ten symbols that have a minute archive,
    # then re-prices the parent tier at that resolution: shrink 0.42, cost 9.83 bp, net
    # -0.75 pp/yr -> CLOSE_LINE, and +1.31 pp even at the one-tick floor.
    ("etf_spread_calibration",
     ["python", "scripts/etf_spread_calibration.py", "check"],
     ["python", "scripts/etf_spread_calibration.py", "run"]),
    # r2460: the calibration above leaned on five broad-index ETFs, which is not the book.
    # This leg replaces the estimator with the quotation grid: one 0.001 tick is a hard
    # FLOOR on the spread, and at the book's mean price it is 8.76 bp -> 10.76 bp round
    # trip against a -7.66 bp gross edge. No bucket pays that floor and keeps the edge;
    # the 2.0-3.0 CNY band clears +2.22 pp at one tick but +0.17 pp at two, so it is a
    # hypothesis for the next prereg, not an edge. ~20s full rebuild.
    ("etf_top200_tick_floor",
     ["python", "scripts/etf_top200_tick_floor.py", "check"],
     ["python", "scripts/etf_top200_tick_floor.py", "run"]),
    # r2461: the floor above bucketed names by ABSOLUTE price (0.8/1.2/2.0... CNY), edges picked off
    # the read (its own prereg §6). This leg re-buckets the same book by GRID WIDTH: one 0.001 tick
    # is 0.001/price, so "one step <= X bp" is a rule a person can write. Splitting the 2.0-3.0 CNY
    # band (one step 3.33-5 bp) into [3,4) and [4,6) bands drops the best one-tick net from +2.22 to
    # +1.61 pp -- under the +2.0 gate on every band -> CLOSE_LINE_NO_REACHABLE_GRID. The parent's
    # pass was a bucket-edge artifact, not an edge. ~20s full rebuild.
    ("etf_top200_grid_rule",
     ["python", "scripts/etf_top200_grid_rule.py", "check"],
     ["python", "scripts/etf_top200_grid_rule.py", "run"]),
    # r2462: the grid rule above closed a book that is not the one we trade (top-200 Thursday).
    # This leg asks it of the production book: `nobond_vt08` charges one constant 10 bp/side,
    # but an ETF quotes 0.001 CNY -- 20 bp of a 0.5 CNY fund, 3.3 bp of a 3 CNY one. Three runs
    # of the production engine on one path (zero / constant / per-name grid) say the constant is
    # CONSERVATIVE: traded notional costs 3.53 bp/side at the measured grid and no name this
    # book ever traded is dearer than 7.8 bp. ~80s full rebuild (panel build dominates).
    ("etf_book_grid_floor",
     ["python", "scripts/etf_book_grid_floor.py", "check"],
     ["python", "scripts/etf_book_grid_floor.py", "run"]),
    # r2463: one grid is a LOWER bound on a fill. This leg stacks the same ruler (k = 1/2/3):
    # 3.53 / 8.60 / 13.67 bp/side -> CAGR +12.42 / +11.68 / +10.96%, all above the +2.0%
    # keep line; the 10 bp constant is ~2.28 grids of walking; k=1 reproduces r2462 bit for
    # bit (control). ~80s full rebuild (panel build dominates, the three runs are ~2s each).
    ("etf_book_grid_ladder",
     ["python", "scripts/etf_book_grid_ladder.py", "check"],
     ["python", "scripts/etf_book_grid_ladder.py", "run"]),
    # r2468: r2465 put cost on the year axis, r2462/r2463 on the depth axis; this leg crosses them
    # -- one row per calendar year, one column per grid depth -- to answer the reader's actual
    # question: does one more grid turn the thin year into a loser? Verdict DEPTH_EATS_HALF_A_YEAR;
    # no year goes negative by k=3; the worst cell is 2026 (part-year) at k=3, where cost is 86.9%
    # of that year's gross, and each extra grid eats 32.6 pp of it -- a column the face recomputes
    # (r2467 wrote it as prose). k=1 reproduces r2462's rule (C1'). ~90s full rebuild.
    ("etf_book_cost_depth_year",
     ["python", "scripts/etf_book_cost_depth_year.py", "check"],
     ["python", "scripts/etf_book_cost_depth_year.py", "run"]),
    # r2470: the audit says 24 sections read a bar newer than the page's ticket bar; this face
    # puts a scale on that confusion -- under each ahead section, how far does the same field
    # move in one book day (12-02 -> 12-03 published deltas; the 12-03 -> 12-04 move has no
    # ticket and is never estimated). Two published files, no network, no calendar; <.5s.
    ("etf_book_ahead_day_weight",
     ["python", "scripts/etf_book_ahead_day_weight.py", "check"],
     ["python", "scripts/etf_book_ahead_day_weight.py", "run"]),
    # r2521: five faces written in r2515-r2520 had no leg, so nothing on this chain could
    # ever re-derive them -- the r1282 orphan class (a face that publishes and is read by
    # nobody's round). Wiring them closes that family. Three of the five (lag_yearbook /
    # benchmark_caliber / free_day_leverage) only got a freshness arm THIS round: they had
    # promised "STALE when the panel moves" in their own docstrings while the check compared
    # nothing but internal arithmetic, so a new bar froze them silently at 2026-12-04. They
    # now read the production card's cutoff (one JSON, ~0s) instead of rebuilding the
    # 1,719-file panel (56s measured) -- the card's own leg runs earlier and pays that read,
    # so a stale reference is repaired upstream (r1651 writer-before-reader).
    ("etf_book_lag_yearbook",
     ["python", "scripts/etf_book_lag_yearbook.py", "check"],
     ["python", "scripts/etf_book_lag_yearbook.py", "run"]),
    ("etf_book_benchmark_caliber",
     ["python", "scripts/etf_book_benchmark_caliber.py", "check"],
     ["python", "scripts/etf_book_benchmark_caliber.py", "run"]),
    ("etf_book_free_day_leverage",
     ["python", "scripts/etf_book_free_day_leverage.py", "check"],
     ["python", "scripts/etf_book_free_day_leverage.py", "run"]),
    ("astock_resid_veto_size_split",
     ["python", "scripts/astock_resid_veto_size_split.py", "check"],
     ["python", "scripts/astock_resid_veto_size_split.py", "run"]),
    ("astock_resid_veto_size_dense",
     ["python", "scripts/astock_resid_veto_size_dense.py", "check"],
     ["python", "scripts/astock_resid_veto_size_dense.py", "run"]),
    # r2523: the r2519/r2520 pair only ever reported a pooled 2020-2026 number; this leg
    # keeps the by-year split of the same non-overlapping grid on the chain, so the
    # "small caps positive in 6/6 qualifying years, but 2026 alone is t=0.63" reading is
    # re-derived whenever the panel advances (freshness borrowed from the layer card).
    ("astock_resid_veto_size_era",
     ["python", "scripts/astock_resid_veto_size_era.py", "check"],
     ["python", "scripts/astock_resid_veto_size_era.py", "run"]),
    # r2524: r2519-r2523 all report GROSS B-A; this leg prices the bill and reports net
    # side by side, so "is 2026 weak because the signal decayed or because turnover grew?"
    # is re-derived whenever the panel advances. The bill is constant (~0.028pp/period);
    # the decay is in the gross signal, and turnover falls (0.587 -> 0.249), so not crowding.
    ("astock_resid_veto_year_cost",
     ["python", "scripts/astock_resid_veto_year_cost.py", "check"],
     ["python", "scripts/astock_resid_veto_year_cost.py", "run"]),
    # r2526: the calendar year is the wrong bucket for "is 2026 weak?" -- pooled IC is
    # -0.0611 (t=-4.70) but only 3 of 7 years separate from zero and the two halves are
    # nearly identical (-0.0597 vs -0.0625), so 2026 is a trough in an oscillation.
    ("astock_resid_veto_ic_year",
     ["python", "scripts/astock_resid_veto_ic_year.py", "check"],
     ["python", "scripts/astock_resid_veto_ic_year.py", "run"]),
    # r2527: the year bucket hides the path. Sliding a 6-period window over the same net
    # B-A series puts the rule's deepest drawdown in six years at -0.3047pp (2025-12-11..
    # 2026-05-18) and the stretch after it at +0.3099pp (36th percentile) -- a V inside
    # 2026, not a slow decay. Percentiles count non-overlapping blocks only, and never a
    # block that shares a period with the current window (r2520: a stretch is not its
    # own history; a flat panel ranks at 0.50, not 1.00).
    ("astock_resid_veto_roll",
     ["python", "scripts/astock_resid_veto_roll.py", "check"],
     ["python", "scripts/astock_resid_veto_roll.py", "run"]),
    # r2528: every face above reports the paired B-A difference, which is a
    # diagnostic, not an account. This leg prints the book an owner would hold --
    # CAGR / vol / Sharpe / max drawdown / per-year path for the whole pool, the
    # small tercile, and the small tercile with the residual top quintile vetoed.
    # Reading: veto adds +4.37pp CAGR and +0.12 Sharpe but only 0.47pp of a ~30%
    # drawdown -> VETO_ADDS_RETURN_ONLY (frozen margins: Sharpe +0.10, dd 1.00pp).
    ("astock_resid_veto_book_risk",
     ["python", "scripts/astock_resid_veto_book_risk.py", "check"],
     ["python", "scripts/astock_resid_veto_book_risk.py", "run"]),
    # r2529: the book face asked "can an exposure cap pull the -29% drawdown down?".
    # This leg answers it: cutting exposure is *linear* -- flat 50/70/85 arms carry
    # Sharpe 0.6703/0.6706/0.6707 against raw 0.6708 (spread 0.0004), so a cap only
    # sells size, never improves the unit of risk. A volatility target buys +0.026
    # Sharpe at best (inside the 0.05 noise band), and a mechanical drawdown stop is
    # destructive: Sharpe 0.248, CAGR 17.58% -> 2.99%, drawdown 1.19pp *deeper*.
    # Verdict CAP_COSTS_TOO_MUCH (the shallowest arm costs 7.8pp of CAGR).
    ("astock_resid_veto_risk_cap",
     ["python", "scripts/astock_resid_veto_risk_cap.py", "check"],
     ["python", "scripts/astock_resid_veto_risk_cap.py", "run"]),
    # r2530: r2529 closed every way of shrinking this book's risk from inside
    # (de-lever is linear, vol target is noise, drawdown stop is destructive), so
    # the only honest move left is adding a return source that is not this book.
    # This leg prices that: both books as period returns on the SAME non-overlapping
    # 20-day grid, then a mix grid. Reading: rho 0.124 (Pearson) / 0.213 (Spearman),
    # both-down 23.3% of periods, and a 20% residual allocation lifts Sharpe
    # 1.132 -> 1.241 (+0.109, just over the frozen 0.10 edge) while the drawdown
    # stays flat (-7.77% -> -7.47%) -> MIX_BEATS_BOTH. The grid is flat between
    # w=0.1 (1.238) and w=0.2 (1.241), so the reading is "a small allocation
    # helps, the exact weight is not identified".
    ("book_mix_resid_etf",
     ["python", "scripts/book_mix_resid_etf.py", "check"],
     ["python", "scripts/book_mix_resid_etf.py", "run"]),
    # r2533: the +0.109 mix gain above is smaller than one standard error, and the
    # honest question is whether it is the pair aligning or just the arithmetic of
    # adding a high-vol low-correlation sleeve. This leg runs all 72 circular
    # rotations of the sleeve as an exact placebo: observed 1.241 sits at the 85th
    # percentile of rotations (median 1.304) -> MIX_GAIN_IS_ARITHMETIC. Cheap
    # (one panel load), deterministic (no RNG), and it moves when either upstream
    # book moves, so it belongs in the chain beside its parent face.
    ("book_mix_resid_placebo",
     ["python", "scripts/book_mix_resid_placebo.py", "check"],
     ["python", "scripts/book_mix_resid_placebo.py", "run"]),
    # r2535: the residual-veto book's money may come from re-deciding every 20 days
    # rather than from one good initial pick. Cheap (one panel load, numpy masks) and
    # it moves whenever the upstream grid moves, so it runs beside its parent face.
    ("astock_resid_veto_book_sticky",
     ["python", "scripts/astock_resid_veto_book_sticky.py", "check"],
     ["python", "scripts/astock_resid_veto_book_sticky.py", "run"]),
    # r2537: r2536 narrowed the page-vs-menu disagreement on one ticket to 1.10pp and
    # stopped there, treating one of the two numbers as the truth. Both are target/beta_hat
    # and beta_hat is one estimator; this leg prices the band across windows (27.80pp of k
    # at the 0.20 tier on 2026-12-04) so 1.10pp stops being the headline. One panel load,
    # no RNG, and it goes STALE when the panel advances past the bar it priced.
    ("etf_book_beta_estimator_spread",
     ["python", "scripts/etf_book_beta_estimator_spread.py", "check"],
     ["python", "scripts/etf_book_beta_estimator_spread.py", "run"]),
    # r2538: r2537 showed the ticket delivers about two thirds of the beta it promises and that
    # swapping the estimator cannot fix it. The other half of the chain is the permission rule
    # (`permitted_k = min over readings`, i.e. target / largest beta). This leg prices five
    # permission policies on the same points and the same forward windows, so "the rule is
    # where the beta went" is answered with a number instead of a guess. It currently answers
    # NO: min issues the graded-book k on 100% of points but swapping buys only 0.79pp of an
    # 8.05pp shortfall. One panel load, no RNG, STALE when the panel advances past its bar.
    ("etf_book_beta_delivery_policy",
     ["python", "scripts/etf_book_beta_delivery_policy.py", "--check"],
     ["python", "scripts/etf_book_beta_delivery_policy.py"]),
    # r2548: the supply floor's red is printed as UNADJUDICABLE_PHASE, but that word belongs to
    # the ruler the receipt cites (Y4), which r1429's fixture election disqualified. This leg
    # re-reads the same five phases on the elected ruler and prints whether the refusal is the
    # same word on all five -- the difference between "wrong book" and "wrong ruler". It reads
    # two published receipts and reprices nothing; check is a 0.2s re-derivation.
    ("etf_book_elected_ruler_phases",
     ["python", "scripts/etf_book_elected_ruler_phases.py", "check"],
     ["python", "scripts/etf_book_elected_ruler_phases.py", "run"]),
    # r2552: r2551 measured the floor crossing at 35 names and priced its cost as 3.71pp of
    # drawdown. This leg costs the other way out: the same wide book wrapped in the
    # production 8% vol target, plus the narrow book with the same wrapper so the comparison
    # is fair. Four arms on one engine, and the width face's two raw cells are recomputed as
    # a reproduction gate (they come back bit-identical, so the two faces may be read
    # together). STALE when the panel advances past the bar it priced; check re-derives the
    # verdict from the published face in ~0.1s.
    ("etf_book_width_vol_tradeoff",
     ["python", "scripts/etf_book_width_vol_tradeoff.py", "check"],
     ["python", "scripts/etf_book_width_vol_tradeoff.py"]),
    # r2553: four receipts each answer one door in their own units (years, CNY, pp of
    # drawdown), and nobody printed the ORDER. This leg is aggregation only -- every number
    # is copied from the receipt named beside it, with that receipt's own date -- and it
    # prints which door is shut first for each candidate. STALE as soon as any of the five
    # inputs moves: the check compares their sha256 before it compares any reading.
    ("etf_book_admission_gap",
     ["python", "scripts/etf_book_admission_gap.py", "check"],
     ["python", "scripts/etf_book_admission_gap.py", "run"]),
    # r2554: the rule book's three circuit breakers are written in portfolio terms (day 3%,
    # week 5%, month 8%), and none of them is a drawdown line. This leg re-runs the book
    # with each brake in the loop, so "the written -8% line never fires on this book" (worst
    # month -7.03%, 0.97pp away) is a paid measurement and not a reading of a curve. STALE
    # as soon as any upstream receipt moves; check re-derives all six arms (~70s), so the
    # leg budget below covers a refresh plus that probe.
    ("etf_book_brake_sensitivity",
     ["python", "scripts/etf_book_brake_sensitivity.py", "--check"],
     ["python", "scripts/etf_book_brake_sensitivity.py"]),
    # r2555: r2553 priced the width bill as 3.71pp of drawdown and r2554 showed the rule
    # book's brakes never touch it. Neither asked WHAT the wider book actually holds. This
    # leg sweeps one book's width and reads the class mix: commodity weight falls
    # 25.2% -> 11.2% while equity rises 66.7% -> 85.5%, and inside the deepest window
    # (2021-09-14 -> 2022-11-01) equity loses 28.73% while commodity is +0.73%. So
    # widening is not diversification here, it is dilution of the only sleeve that held.
    # The control is an engine identity (W.run_book == A.run_with_attribution on the same
    # panel, 0.1298 both), not a frozen published number -- the panel grows.
    ("etf_book_class_weight_by_width",
     ["python", "scripts/etf_book_class_weight_by_width.py", "run", "--check"],
     ["python", "scripts/etf_book_class_weight_by_width.py", "run"]),
    # r2557: splits the -25.93% into a beta leg and a selection leg on two rulers (holdings
    # beta vs a window regression), then prices the one lever the split suggests (ex-ante beta
    # cap). The control is an ensemble of 20 random books against the equal-weight pool -- one
    # draw is a sample, not a control (first run landed 3.12pp out on a 3.0pp tolerance).
    ("etf_book_drawdown_mechanism",
     ["python", "scripts/etf_book_drawdown_mechanism.py", "run", "--check"],
     ["python", "scripts/etf_book_drawdown_mechanism.py", "run"]),
    # r2558: the head-to-head r2557 asked for. Two NAME-level repairs (own 120-bar trend,
    # beta<=1.0 veto) run through the same N35_R20 engine and are measured on the one window
    # r2557 named. The control is engine identity to 1e-9; the window ruler takes its peak
    # from inside the window only (borrowing an outside peak would make every arm look worse).
    ("etf_book_resid_repair",
     ["python", "scripts/etf_book_resid_repair.py", "run", "--check"],
     ["python", "scripts/etf_book_resid_repair.py", "run"]),
    # r2559: r2558 left two debts -- "how much of the +4.43pp is picking better names vs
    # holding less" and RR4's "an arm that refuses to hold is cash in disguise". Four books
    # on one ruler: base / veto_hold / veto_cash / base_same_skip_cash (the veto's skip
    # CALENDAR applied to the base book), so the drawdown gain splits into a cash leg and a
    # selection leg that sum exactly. Controls are engine identity to 1e-9 plus the
    # calendar-transfer identity (forced calendar on the base book must equal the thin book's
    # cash mode bit for bit -- otherwise the decomposition measures the calendar's bug).
    ("etf_book_veto_decomposition",
     ["python", "scripts/etf_book_veto_decomposition.py", "run", "--check"],
     ["python", "scripts/etf_book_veto_decomposition.py", "run"]),
    # r2560: r2555 measured the squeeze; r2563 already paid for the pinning question with a
    # WEIGHT re-scaling floor (FLOOR_PARTIALLY_RESTORES, 2.06pp of 10.2pp, a third of the
    # capacity). This leg answers the part r2563 left unnamed -- how big the mix channel is --
    # with a second, independent mechanism: a per-decision NAME quota of
    # ceil(floor*n_hold) commodity names picked by the same score, floors {0, 0.15, 0.30} over
    # widths {5, 12, 20, 35}. floor=0 reproduces the engine bar for bar (1,677 bars,
    # max_abs_diff 0.0) so the selection swap provably does not move the control arm.
    # Reading: width_effect -10.22pp, floor_effect +0.31pp at N35/15% (+0.99pp at 30%) ->
    # mix share 3.0%. Two different floor mechanics agreeing is the point: the squeeze is a
    # symptom, not the lever. No capacity column here (r2563 carries it).
    ("etf_book_commodity_floor_attribution",
     ["python", "scripts/etf_book_commodity_floor_attribution.py", "run", "--check"],
     ["python", "scripts/etf_book_commodity_floor_attribution.py", "run"]),
    # r2561: the mix channel left ~9.9pp unnamed and r2560 named the tail of the ranking as
    # the candidate. Equal weights make the wide book EXACTLY (5/35) head + (30/35) tail, so
    # this leg is arithmetic and not a second backtest: the tail sleeve's own worst 14 months
    # ARE the wide book's (-28.52% vs -25.93%, own peak->trough 2021-09-14->2022-11-01), while
    # the narrow book's own worst sits in 2024-07->2024-09 at -15.71%. The head sleeve of the
    # wide book reproduces the narrow book bar by bar (1,677 bars, diff 6.7e-15), so the two
    # sleeves are the same selections and the ladder adds up to the book (dev 2.1e-17).
    ("etf_book_rank_ladder_width",
     ["python", "scripts/etf_book_rank_ladder_width.py", "run", "--check"],
     ["python", "scripts/etf_book_rank_ladder_width.py", "run"]),
    # r2857: the top-5 pricing face was published since r2561 with NO leg on either the
    # chain or the smoke -- nothing ever asked it whether it was current, and its bare
    # `check` word fell into the writer (r2782 family). Gate installed this round.
    ("etf_book_top5_pricing",
     ["python", "scripts/etf_book_top5_pricing.py", "check"],
     ["python", "scripts/etf_book_top5_pricing.py", "run"]),
    # r2563: r2559's +4.43pp was read inside ONE drawdown window and its own milestone asked
    # for a second one. Sweep 24 one-year windows (step 60 bars) with the frozen rules: 9 of
    # 21 live windows helped >=0.5pp, median +0.19pp, median window pays 1.92pp of return
    # (48% of windows pay >=2pp). The post-hoc era split says where the help lives: windows
    # starting before 2023-09 -> 9/12 helped (median +2.15pp, cost -0.81pp); after -> 0/9
    # helped (median 0.00pp, cost -5.99pp, worst -19.41pp). Three windows are excluded as
    # veto-idle: a book that never traded prints a 0.00 drawdown and would otherwise be
    # counted as protection it never provided (the first run of this face did exactly that).
    ("etf_book_veto_window_sweep",
     ["python", "scripts/etf_book_veto_window_sweep.py", "run", "--check"],
     ["python", "scripts/etf_book_veto_window_sweep.py", "run"]),
    # r2567: r2566 priced the floor on the NORMAL day and printed the worst day only as a warning
    # (8.06m at the 4e8 floor = 40% of the gate). Spreading it over every rebalance says it is not
    # a tail: the N5 book misses the 20m gate on 83 of 83 measured rebalances and N35 on 84 of 84,
    # while worst/median is only 0.49 -- the gap to the gate is 16x, not one bad day. Both levers
    # are priced: the floor that makes EVERY day fit costs N5 the entire return (-0.55% with 41%
    # in cash and 2.9 names held) and leaves N35 36.5% at 2e8; declining to trade on short days
    # degenerates into never buying at that gate (0 of 84 executed, 0.00%). floor=0 and defer-gate=0
    # both reproduce run_book bit for bit, and all twelve r2566 rows re-derive with dev = 0.0.
    ("etf_book_capacity_worst_day",
     ["python", "scripts/etf_book_capacity_worst_day.py", "--check"],
     ["python", "scripts/etf_book_capacity_worst_day.py"]),
    # r2572: r2567 priced the two levers that stop trading (a per-name floor and full deferral)
    # and both said "you cannot have the book" at the 20m gate. The third lever is the one a desk
    # uses -- fill the part the gate bears and carry the remainder. s = cap/gate on the intended
    # deltas, so that bar's amt row and that bar's intended trade are the only inputs. At 20m the
    # partial arm keeps 56.4% of N5 CAGR and 70.8% of N35 where full deferral keeps 0.0% of both
    # (deferral executes zero rebalances there); the cost is printed, not hidden: mean cash weight
    # and the distance still to travel. gate=0 reproduces run_book bit for bit (max dev 0.0).
    ("etf_book_capacity_partial_fill",
     ["python", "scripts/etf_book_capacity_partial_fill.py", "--check"],
     ["python", "scripts/etf_book_capacity_partial_fill.py"]),
    # r2643: three faces in this repo answered "how much can this book hold" with 1% ADV
    # ceilings of 0.94M, 4.59M and 20M. This leg puts two ADV rulers (the fill bar's own
    # traded value / the name's 20-bar median) x three quantiles side by side on ONE book
    # and ONE fill list: the 20,000,000 floor is 13.2%-24.0% of ADV, not 1% (1% capacity
    # 0.83-0.94M). Its check reproduces the published `etf_book_capacity_rule` flat-arm
    # ceiling to 2e-6 and re-derives the tail x smoothing identity.
    ("etf_book_capacity_ruler_matrix",
     ["python", "scripts/etf_book_capacity_ruler_matrix.py", "check"],
     ["python", "scripts/etf_book_capacity_ruler_matrix.py", "run"]),
    # r2644: r2643 measured the walkforward 5-name book and said so -- the delivered basket
    # is `nobond_vt08` (bond-free, 8% vol target), whose de-levered size asks a smaller share
    # of ADV for the same NAV. Reading its own engine diag back into fills: the 20,000,000
    # floor is 10.7%-25.1% of ADV (mean scale 0.697, full size only 15.5% of rebalances) and
    # 1% participation buys 0.80-1.88M. The check refuses a face whose CAGR no longer
    # reproduces `etf_nobond_vt.json`'s nobond_vt08 (absolute drift 0.0, tol 1e-6) -- the
    # fills would then not be the production book's.
    ("etf_book_capacity_production_fills",
     ["python", "scripts/etf_book_capacity_production_fills.py", "check"],
     ["python", "scripts/etf_book_capacity_production_fills.py", "run"]),
    # r2645: the year gate derives C1 capacity as 5 x 0.05 x SUM(ADV of the live slots) while
    # its own docstring says the book holds five names equally -- and its own decision block
    # already reads the WEAKEST slot, "not their sum". Measured on the gate's published inputs:
    # the sum ruler reads 32,543,371 (C1 passes 20,000,000) and the equal-weight ruler reads
    # 16,244,314 (81% of the floor) -- ratio 2.00337, confirmed twice (capacity ratio and
    # sum/(n*min) of the same two ADV readings). The ledger then closes to r2644's fills
    # capacity with gap 0.00 over three named factors (sum->slot 2.003, live picks->average
    # rebalance 2.485, full size->observed scale 1.435). No gate verdict is changed by this leg.
    ("etf_book_capacity_slot_vs_sum",
     ["python", "scripts/etf_book_capacity_slot_vs_sum.py", "check"],
     ["python", "scripts/etf_book_capacity_slot_vs_sum.py", "run"]),
    # r2570: r1773's "stretched = 3.0pp over the basket" is ONE number applied to every asset
    # class the ticket can hold, and it was read off domestic equity funds. Measured on the
    # premium panel (48 funds, 2020-01-02..2026-09-24): bond p95 = 0.31pp, commodity 2.83pp,
    # equity 2.93pp, crossborder 7.64pp -- so the line is roughly equity's 95th percentile and
    # only ~80th for crossborder, where it fires on 21.4% of observations (equity 4.7%,
    # bond 0.0%). On today's ticket it flags exactly one leg (159655, 7.21pp, 6,210.21 CNY)
    # and that leg's own class line does not -- and the leg's own history agrees (995 obs,
    # p95 7.98pp, 31.9% of days above 3pp). The verdict is about the RULER, not the book:
    # CLASS_LINE_MISMATCH / TODAY_FLAG_IS_CLASS_NOISE. Reversion is not measured here.
    ("etf_book_premium_line_class",
     ["python", "scripts/etf_book_premium_line_class.py", "--check"],
     ["python", "scripts/etf_book_premium_line_class.py", "run"]),
    # r2580: r2579 closed with one pointer -- take the n term out of the year
    # gate's top-2 statistic -- and this leg is that pointer's receipt. Four
    # arms on the r2578 grid (270 cells): convert the line (B), leave it
    # unconverted as a control (C), and make the COUNT n-free by taking the
    # best ceil(n/2) years (D). Result: 24 flips -> 16 / 28 / 15, so no arm
    # reaches zero; splitting by which lengths are compared shows B helps only
    # for adjacent lengths (14 -> 3 on h in {4,5}) and does nothing for a jump
    # (14 -> 15 on h in {4,6}), because appending a real year changes the book
    # rather than the ruler. Cheap leg: reads one local receipt, re-derives all
    # 270 cells, asks no network.
    ("etf_book_year_gate_nfree_ruler",
     ["python", "scripts/etf_book_year_gate_nfree_ruler.py", "check"],
     ["python", "scripts/etf_book_year_gate_nfree_ruler.py", "run"]),
    # r2715: r2714's "edge throughout" was measured on the 35-name width book, not on the
    # book the desk would buy. This leg pins the delivery-arm face: every arm is priced in
    # the caliber the money is executed in (entry_lag=1), the reproduction gate reads at
    # published precision, and every pp is also printed in yuan at the stored capital.
    # Registered late (r2716) -- r2715 ran under a contention probe and deliberately did
    # not touch the shared leg table.
    ("etf_book_delivery_arm_excess",
     ["python", "scripts/etf_book_delivery_arm_excess.py", "check"],
     ["python", "scripts/etf_book_delivery_arm_excess.py", "run"]),
    # r2716: results/etf_nobond_vt.json publishes three vol-target arms (no target / 8% /
    # 12%) and the 12% one had never been read next to the 8% one. This leg re-derives the
    # dial face: the binding share (does the knob ever take size off the book), Calmar (the
    # knob's whole trade is return for drawdown), the rolling excess shape on r2714's ruler,
    # and the money columns at the stored capital. Verdict: EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL.
    ("etf_book_voltarget_dial",
     ["python", "scripts/etf_book_voltarget_dial.py", "check"],
     ["python", "scripts/etf_book_voltarget_dial.py"]),
    # r2758: card 31 priced the guardrail's monthly contribution against DCA-ing 510300, but
    # that answer is only worth publishing if it is not an artefact of which day inside the
    # month the sweep happened to pick. This leg holds every card-31 parameter fixed and moves
    # only the day offset (1/5/10/15/20), so the guardrail's sentence can carry the measured
    # magnitude of "pick another day". Its check re-derives the verdict from the published
    # readings; its refresh replays the panel (~90s), so it rides near the end.
    ("etf_book_dca_day_offset",
     ["python", "scripts/etf_book_dca_day_offset.py", "check"],
     ["python", "scripts/etf_book_dca_day_offset.py", "run"]),
    # r2760: two capacity rulers sit on the shelf ~65x apart -- the money ruler keeps the rule
    # ahead of pool equal weight out to 1e8 NAV, the 1% participation ceiling calls only
    # 1.53M deployable -- and the live ticket's own line reads 2.47M. This leg prices that
    # line directly and says which ruler binds there, so the answer follows the ticket
    # instead of being re-derived by hand. Its check re-reads the published readings; its
    # refresh re-walks the panel (~60s), so it rides at the end.
    ("etf_book_capacity_at_question",
     ["python", "scripts/etf_book_capacity_at_question.py", "check"],
     ["python", "scripts/etf_book_capacity_at_question.py", "run"]),
    # r2762: ⑥b quotes the year face (2020-2026 per-year net vs same-pool equal weight), and
    # that face had no leg at all -- it sat at cutoff 2026-12-09 while the panel was at 12-10,
    # i.e. the r2475 shape again (a reader face priced off a producer nobody refreshes). Its
    # check now prints STALE (rc2) when the face is behind the panel's own last bar; run
    # replays the walk (~40s), so it rides at the end.
    ("etf_book_2026_recurrence",
     ["python", "scripts/etf_book_2026_recurrence.py", "check"],
     ["python", "scripts/etf_book_2026_recurrence.py", "run"]),
    # r2772: r2768 wrote the preflight gate (seven questions a desk asks before acting)
    # and gave it no leg -- so the one face whose whole job is "is anything wrong right
    # now" sat one generation behind the faces it judges, and the CEO page had no way to
    # show it. It is pure read + one write (~1s), so it runs every row rather than
    # probing: its reading IS the present tense, and a check would only compare a stamp
    # against itself. rc!=0 is recorded, never fatal -- a red door must be reported by
    # the page it feeds, not hidden by a chain that aborts.
    ("etf_book_preflight", ["python", "scripts/etf_book_preflight.py"]),
    # r2803: the factor-survival face (r2802) went green with no driver -- the r1282
    # shape, and the same debt every research face paid this week. check re-reads the
    # face on disk (0.2s); run re-prices six-factor arms (20 engine calls, ~55s), so
    # it rides behind the check. No consumer yet: the CEO page does not quote it.
    ("etf_book_factor_survival",
     ["python", "scripts/etf_book_factor_survival.py", "check"],
     ["python", "scripts/etf_book_factor_survival.py", "run"]),
    # r2774: the four-family scan closes the score at six faces. It sits after
    # `etf_nobond_vt` (the ruler it replays) and before the CEO page. check is a read of
    # the stored readings plus a comparison of the published baseline it replayed, so it
    # can say STALE when that baseline is re-priced above it; run costs ~70s (panel build
    # 34s + five arms), which is why it rides behind the check instead of running every row.
    ("etf_factor_family_scan",
     ["python", "scripts/etf_factor_family_scan.py", "check"],
     ["python", "scripts/etf_factor_family_scan.py", "run"]),
    # r2833 (r2832's next-pointer): the witness reports `signed_capital_cny` as SOLE on three
    # rows and asked for a second independent face. That request was the wrong shape: the
    # signed ¥ is not computed anywhere, it is declared -- seven module literals plus three
    # spots inside every ticket card. A "second ruler" could only reprint the same literal.
    # This census measures independence where it actually lives: do all the declarations and
    # all the printing faces carry one number? It sits after the faces it reads and before the
    # page, so one run leaves it current against both.
    ("etf_book_signed_capital_origin",
     ["python", "scripts/etf_book_signed_capital_origin.py", "check"],
     ["python", "scripts/etf_book_signed_capital_origin.py", "run"]),
    # r2904: this leg reads EVERY results/etf_book_*.json face (its stale probe compares
    # mtimes of the whole glob) and r2901-r2903 showed the reader sitting ahead of a writer:
    # etf_book_signed_capital_origin writes its own etf_book_*.json face, so whenever that
    # census refreshed, this witness was STALE on the very next check. Same family as r2766
    # (face must not stand in front of its producer). It now sits after the census it reads
    # and remains the last etf_book reader before the page.
    # r2825 (the r2807/r2810 next-pointer): the money-face witness reads every
    # etf_book_*.json face, so it must run after they are written and before the page.
    # Its check is a pure re-derivation from the published rows; when the newest bar has a
    # signed money field that only ONE face prints, check exits 4 -- a red a rebuild cannot
    # cure, and the text never says "stale", so run_leg records it instead of re-running.
    # It says STALE (rc2) only when an input face is newer than its own, which is the one
    # repair that does help.
    ("etf_book_money_face_witness",
     ["python", "scripts/etf_book_money_face_witness.py", "check"],
     ["python", "scripts/etf_book_money_face_witness.py", "run"]),
    # r2766: the CEO page is the last consumer in this table (see the note at `daily_report`).
    # Its inputs include the ticket, the fill-window pair, the year-gate family, punctuality,
    # late_sheet_price, do_or_wait and the capacity faces -- every one of them is refreshed
    # above this line now, so one chain run produces a page that is current against all of
    # them instead of one bar behind the late ones. The day-word audit rides immediately
    # after it because it reads the page that was just written.
    ("ceo_live_usage", ["python", "scripts/ceo_live_usage.py"]),
    ("live_usage_day_words",
     ["python", "scripts/live_usage_day_words.py", "check"],
     ["python", "scripts/live_usage_day_words.py", "run"]),
    # r2835: the report is the page's consumer, not its sibling. Section 二 prints
    # whether today's LIVE-*.json exists, so while the report ran ~300 lines before
    # `ceo_live_usage` it could only print 「未生成」 on every full-chain run; re-running
    # it by hand after the page existed turned the same face green (36/36 claims, r2835).
    # It now rides after the page; its day-word audit rides after the report.
    ("daily_report", ["python", "scripts/daily_report.py", "run"]),
    # r2766: moved with `ceo_live_usage` to the end of the table (it must read the page that
    # the final producer wrote, not one from 300 lines earlier).
    # r1674: the third paper, and the one that asks the question hardest (37 claimed dates,
    # 48 more sorted into buckets, 7 day words on 2026-11-14). Two things differ from the two
    # shorter papers and both are pinned by this leg: the bar is read per SENTENCE (this page
    # prints today's floor-compliance count next to Friday's book price), and a printed date
    # the twin JSON never mentions is a named finding rather than an unread rule. Reads the
    # published pair only (0.3s).
    ("daily_report_day_words",
     ["python", "scripts/daily_report_day_words.py", "check"],
     ["python", "scripts/daily_report_day_words.py", "run"]),
    # r2803: delivery census (r2799) went green with no driver. It belongs at the very
    # end of the table: its whole reading is "what has origin never seen", so it must
    # observe the tree AFTER every other leg has written its face. It is not a consumer
    # of the page -- it never reads page content -- so it does not break r2766's rule
    # that the page is the last consumer. run = 7.6s (one git cat-file --batch).
    ("delivery_census",
     ["python", "Tools/delivery_census.py", "check"],
     ["python", "Tools/delivery_census.py", "run"]),
]


# Per-leg wall-clock budgets (seconds). A leg killed at the default budget loses
# its work and its face never refreshes, so a budget that is smaller than the
# leg's honest cost is a silent "this face can never be paid for".
# r1634: `etf_book_pre2020_write` was killed at 900.2s while the same command
# finished in 1,217s when run by hand (r1630 13:57:49 -> 14:18:06).
# Budgets are measurements: raise one only with a recorded elapsed time, and
# name a leg that actually exists in LEGS (selftest leg pins both).
LEG_TIMEOUT = {"etf_book_pre2020_write": 2400,
               # r1640: measured 938.3s for the 11-arm family refresh and the leg was
               # killed at the 900s default AFTER every arm had been rebuilt (rc=124) --
               # its 600s budget covered the sweeps only, with publish + `--check` stacked
               # on top. The refresh now spends its budget on the whole run (AUDIT_RESERVE)
               # and the leg's own budget covers 1100s of refresh plus the probe.
               "etf_book_atlas_family": 1500}
DEFAULT_LEG_TIMEOUT = 900


def leg_budget(name):
    return int(LEG_TIMEOUT.get(name) or DEFAULT_LEG_TIMEOUT)


def run_leg(name, cmd, refresh=None, quiet=False):
    """Run one leg; pay the declared refresh ONLY when the probe says the face is stale.

    r1345: a check-only leg goes red the moment the panel advances past the bar its
    face was priced on, and stays red until somebody re-derives it by hand -- three
    legs sat red across two chain records (r1343/r1344) that reported NONZERO and
    moved on. A gate that is permanently red on inherited state is the r1135 trap
    (the cheap repair becomes loosening the assertion). So a leg may declare a
    refresh command, paid only when the probe itself says STALE -- never when it
    says INCONSISTENT, which stays red.
    """
    t0 = time.time()
    budget = leg_budget(name)
    _lines = []
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=budget)
        rc = r.returncode
        text = (r.stdout or "") + (r.stderr or "")
        _lines = (r.stdout or "").strip().splitlines()
        tail = _lines[-1:] or [""]
    except subprocess.TimeoutExpired:
        rc = 124
        text = ""
        tail = ["TIMEOUT after %ds" % budget]
        _lines = tail[:]
    refreshed = None
    # r1581: a leg whose FACE IS MISSING is the same repair as stale -- its producer is
    # declared in the leg table and the face is simply not on disk yet (BLOCKS-2026-11-11 sat
    # rc2 across two chain records while its own build command was listed one tuple below).
    # INCONSISTENT still stays red: that one says the face disagrees with itself, and paying a
    # rebuild would turn the gate into a machine for making red go away (r1345's trap).
    _repairable = ("stale" in text.lower() or "face missing" in text.lower())
    if rc != 0 and refresh and _repairable:
        tr = time.time()
        try:
            rr = subprocess.run(refresh, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=budget)
            refresh_rc = rr.returncode
        except subprocess.TimeoutExpired:
            refresh_rc = 124
        refreshed = {"cmd": refresh, "rc": refresh_rc,
                     "elapsed_sec": round(time.time() - tr, 1)}
        try:
            r2 = subprocess.run(cmd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=budget)
            rc = r2.returncode
            _lines = (r2.stdout or "").strip().splitlines()
            tail = _lines[-1:] or [""]
        except subprocess.TimeoutExpired:
            rc = 124
            tail = ["TIMEOUT after %ds" % budget]
            _lines = tail[:]
    rec = {"leg": name, "rc": rc,
           "elapsed_sec": round(time.time() - t0, 1), "tail": tail[0][:220],
           "tail_lines": " | ".join(_lines[-8:])[:1200],
           "timeout_sec": budget}
    if refreshed:
        rec["refreshed"] = refreshed
    if not quiet:
        note = (" +refresh(rc=%s,%ss)" % (refreshed["rc"], refreshed["elapsed_sec"])) if refreshed else ""
        print(f"{rc:3d} {name:18s} {rec['elapsed_sec']:7.1f}s {tail[0][:110]}{note}",
              flush=True)
    return rec


def selftest():
    """Prove the branch that matters: stale pays the refresh, inconsistent does not.

    Two fixtures, both rc=2 with a refresh declared. Only the one whose probe says
    "stale" may run its refresh; the other must stay red WITH the refresh unspent --
    otherwise the gate has become a machine for making red go away.
    """
    import tempfile
    py = sys.executable
    legs = []

    def _check(name, ok, detail=""):
        legs.append((name, ok, detail))

    with tempfile.TemporaryDirectory() as td:
        flag = os.path.join(td, "refreshed.flag")
        # The probe reads the marker file the refresh writes: red until refreshed.
        probe = [py, "-c",
                 "import os,sys;p=r'%s';done=os.path.exists(p);"
                 "print('ok' if done else 'face is stale: priced on 2026-10-28 while the card is on 2026-10-29');"
                 "sys.exit(0 if done else 2)" % flag]
        refresh_cmd = [py, "-c", "open(r'%s','w').write('1')" % flag]
        rec = run_leg("stale_fixture", probe, refresh_cmd, quiet=True)
        _check("a stale probe pays its refresh once and comes back green",
               rec["rc"] == 0 and rec.get("refreshed", {}).get("rc") == 0,
               "rec=%r" % (rec,))

        flag2 = os.path.join(td, "must_stay_unspent.flag")
        bad_probe = [py, "-c",
                     "import sys;print('face is inconsistent: control arm does not reproduce the cell');sys.exit(2)"]
        bad_refresh = [py, "-c", "open(r'%s','w').write('1')" % flag2]
        rec2 = run_leg("inconsistent_fixture", bad_probe, bad_refresh, quiet=True)
        _check("an inconsistent probe stays red with its refresh unspent",
               rec2["rc"] == 2 and "refreshed" not in rec2 and not os.path.exists(flag2),
               "rec=%r spent=%r" % (rec2, os.path.exists(flag2)))

        rec3 = run_leg("no_refresh_fixture", bad_probe, None, quiet=True)
        _check("a leg without a refresh declared is unaffected",
               rec3["rc"] == 2 and "refreshed" not in rec3, "rec=%r" % (rec3,))

        # r1634: a budget smaller than a leg's honest cost kills the work and the
        # face never refreshes. Prove the budget is honoured AND that the record
        # says which budget it hit, then that the table only names real legs.
        LEG_TIMEOUT["sleep_fixture"] = 1
        try:
            slow = run_leg("sleep_fixture",
                           [py, "-c", "import time;time.sleep(5);print('done')"],
                           quiet=True)
        finally:
            LEG_TIMEOUT.pop("sleep_fixture", None)
        _check("a per-leg budget is honoured and the timeout names it",
               slow["rc"] == 124 and "after 1s" in slow["tail"]
               and slow["timeout_sec"] == 1, "rec=%r" % (slow,))
        _check("default budget applies to unnamed legs",
               leg_budget("some_other_leg") == DEFAULT_LEG_TIMEOUT
               and leg_budget("etf_book_pre2020_write") == 2400)
        _leg_names = {row[0] for row in LEGS}
        _check("every per-leg budget names a real leg",
               all(k in _leg_names for k in LEG_TIMEOUT)
               and all(v > DEFAULT_LEG_TIMEOUT for v in LEG_TIMEOUT.values()),
               "budgets=%r missing=%r"
               % (LEG_TIMEOUT, sorted(set(LEG_TIMEOUT) - _leg_names)))

        # r1581: a face that does not exist yet is repairable -- its producer is declared.
        flag4 = os.path.join(td, "missing_face.flag")
        miss_probe = [py, "-c",
                      "import os,sys;p=r'%s';done=os.path.exists(p);"
                      "print('OK: rebuilt' if done else 'FACE MISSING: BLOCKS-2026-11-11.json');"
                      "sys.exit(0 if done else 2)" % flag4]
        miss_refresh = [py, "-c", "open(r'%s','w').write('1')" % flag4]
        rec4 = run_leg("missing_face_fixture", miss_probe, miss_refresh, quiet=True)
        _check("a FACE MISSING probe pays its declared build and comes back green",
               rec4["rc"] == 0 and rec4.get("refreshed", {}).get("rc") == 0,
               "rec=%r" % (rec4,))

    # The leg table must be structurally readable by the new unpacking, and every
    # declared refresh must be a real argument vector (not a bare string).
    _check("every leg is (name, cmd[, refresh]) with list commands",
           all(len(t) in (2, 3) and isinstance(t[0], str) and isinstance(t[1], list)
               and (len(t) == 2 or isinstance(t[2], list)) for t in LEGS),
           "bad=%r" % ([t[0] for t in LEGS if not (len(t) in (2, 3) and isinstance(t[1], list))],))
    # r2499: a leg name is a primary key, not a label. The resumable runner collects
    # `done` by name and reports COMPLETE on covered positions, so a repeated name both
    # never runs in its later slot (no done-entry can be withheld from it once the first
    # one finished) and still counts as finished. `lane_roster_disk_audit` sat twice in
    # this table from r2441 to r2498 with the second copy unreachable. Two legs may share
    # a command; they may not share a name.
    _dups = sorted({n for n in (t[0] for t in LEGS) if [t[0] for t in LEGS].count(n) > 1})
    _check("every leg name is unique (n=%d)" % len(LEGS), not _dups, "duplicated=%r" % (_dups,))
    # r1640: the count goes in the sentence. "the six" stayed in the name after the seventh
    # was added, so the leg's own label was the one thing on the row a reader could not
    # check against the table (r1234/r1292 class: a name that quotes a number must be the
    # number). The floor (>=6) is the assertion; the count is the reading.
    n_refresh = sum(1 for t in LEGS if len(t) == 3)
    _check("check-only legs declare a refresh (n=%d)" % n_refresh, n_refresh >= 6,
           "n=%d" % n_refresh)
    # r1681: the marks lane was the clearest case of a face with a reader and no producer
    # -- marks_coverage classified permanent holes for eleven of fifteen trading days and
    # every round read them, which is exactly why nothing changed. The guard is the ORDER:
    # a capture leg must sit ahead of its coverage reader. It reads the table, not the
    # disk (whether a capture actually landed is the freshness board's question), so a
    # deleted producer turns this red while a genuine network failure does not.
    _ordered = [t[0] for t in LEGS]
    _check("the marks lane has a producer ahead of its coverage reader",
           "marks_capture" in _ordered and "marks_coverage" in _ordered
           and _ordered.index("marks_capture") < _ordered.index("marks_coverage"),
           "marks legs=%r" % ([n for n in _ordered if n.startswith("marks")],))
    full = chain_record_path(1364)
    scoped = chain_record_path(1364, "fund_premium")
    _check("a --only record cannot overwrite the full-chain record",
           full == "results/_r1364bmc_s6_chain.json"
           and scoped == "results/_r1364bmc_s6_chain.only-fund_premium.json"
           and full != scoped, "full=%r scoped=%r" % (full, scoped))
    _check("a --only record name survives commas and odd characters",
           chain_record_path(1364, "a, b/c") == "results/_r1364bmc_s6_chain.only-a-b_c.json",
           "got=%r" % (chain_record_path(1364, "a, b/c"),))
    # r2417: a --max-legs run is a real full-chain start that stops early, so it must
    # not wear the full-chain record's name either (same reason as r1364), and the
    # journal must close it with chain_partial so resume cannot read it as complete.
    _mpath = chain_record_path(2417, "max-legs40")
    _check("a --max-legs record cannot overwrite the full-chain record",
           _mpath == "results/_r2417bmc_s6_chain.only-max-legs40.json"
           and _mpath != chain_record_path(2417),
           "max=%r full=%r" % (_mpath, chain_record_path(2417)))
    _check("--max-legs closes with chain_partial, never the completion marker",
           closing_event(None) == "chain_done"
           and closing_event(40) == "chain_partial"
           and closing_event(1) != "chain_done",
           "full=%r partial=%r" % (closing_event(None), closing_event(40)))
    _long = ",".join(t[0] for t in LEGS[:23])
    _long_path = chain_record_path(1170, _long)
    _check("a long --only list still yields a writable record name",
           len(_long_path) + len(".tmp") < 120 and "+23-" in _long_path,
           "len=%d path=%r" % (len(_long_path), _long_path))
    _same_prefix = chain_record_path(1170, _long + ",union_one")
    _check("a capped name still separates two subsets sharing a prefix",
           _long_path != _same_prefix and "+24-" in _same_prefix,
           "a=%r b=%r" % (_long_path, _same_prefix))

    # r1858: a chain in flight must be readable without the end record. Prove the
    # progress face names the machine that ran it and that appending cannot raise.
    _ppath = progress_path()
    _mid = "unknown"
    try:
        with open("fleet/machine.json", encoding="utf-8") as _f:
            _mid = str(json.load(_f).get("machine_id") or "unknown")
    except Exception:
        pass
    _check("the progress face is named after the machine that ran the chain",
           _ppath.startswith("results/_s6chain_progress.")
           and _ppath.endswith(".jsonl") and _mid in _ppath,
           "path=%r machine=%r" % (_ppath, _mid))
    with tempfile.TemporaryDirectory() as _td:
        _p = os.path.join(_td, "prog.jsonl")
        _ok1 = progress_append(_p, {"event": "chain_start", "n_legs": 2})
        _ok2 = progress_append(_p, {"event": "leg_done", "leg": "x", "rc": 0})
        _lines = open(_p, encoding="utf-8").read().splitlines()
        _check("one finished leg appends one readable line",
               _ok1 and _ok2 and len(_lines) == 2
               and json.loads(_lines[1])["leg"] == "x",
               "lines=%r" % (_lines,))
        _check("an unwritable progress path is reported, never raised",
               progress_append(os.path.join(_td, "nope", "x.jsonl"), {"a": 1}) is False,
               "no exception expected")

    passed = sum(1 for _, ok, _ in legs if ok)
    for name, ok, detail in legs:
        print(("[PASS] " if ok else "[FAIL] ") + name + ("" if ok else " | " + detail))
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


# Windows refuses a path over MAX_PATH (260) with OSError [Errno 22]; the repo root alone
# eats ~50 chars on the shallowest machine, so the scope slug gets a fixed budget rather
# than the whole leg list.
ONLY_SLUG_MAX = 60


def chain_record_path(round_no, only=None) -> str:
    """Where a chain record goes: the run scope belongs in the name.

    r1364: `--only <leg>` wrote to the same path as a full-chain run and clobbered
    results/_r1361bmc_s6_chain.json (101 legs -> 1). An atomic replace (r1343)
    protects against a torn write, not against a smaller run wearing the big
    run's name -- the file has to say what it measured.
    """
    if only:
        names = sorted(w.strip() for w in str(only).split(",") if w.strip())
        raw = "-".join(names)
        slug = "".join(c if (c.isalnum() or c in "-_") else "_" for c in raw)
        # r1170: a 23-leg --only run produced a 208-char file name and the record write died
        # with OSError [Errno 22] *after* every leg had already returned rc0 -- the work was
        # real and the evidence was thrown away by the naming rule. Cap the readable prefix
        # and fingerprint the full list, so the name still says what it measured and two
        # different subsets can never share one file.
        if len(slug) > ONLY_SLUG_MAX:
            digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
            head = "".join(c if (c.isalnum() or c in "-_") else "_" for c in raw[:ONLY_SLUG_MAX - 22])
            slug = "%s+%d-%s" % (head.rstrip("-_"), len(names), digest)
        return f"results/_r{round_no}bmc_s6_chain.only-{slug}.json"
    return f"results/_r{round_no}bmc_s6_chain.json"


def progress_path():
    """Where the live per-leg progress line goes.

    r1858: the record above is written once, at the end, so a chain still in flight
    has no readable state at all. This round inherited a chain started 01:15 by a
    dead window and had to reconstruct 75 minutes of progress by guessing from
    results/ mtimes. One append-only line per finished leg answers "how far is it
    and which leg is it paying for" without touching the record.
    """
    machine = "unknown"
    try:
        with open("fleet/machine.json", encoding="utf-8") as f:
            machine = str(json.load(f).get("machine_id") or "unknown")
    except Exception:
        pass
    safe = "".join(c if (c.isalnum() or c in "-_") else "_" for c in machine)
    return "results/_s6chain_progress.%s.jsonl" % safe


def progress_append(path, obj):
    """Best effort: progress that can kill the chain is worse than no progress."""
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def closing_event(max_legs):
    """r2417: how a run announces it stopped.

    A truncated run answers ``chain_partial``; only a run that walked every leg in
    scope may write ``chain_done`` (resume treats that event as a completion marker,
    so a partial run wearing it would read as finished with hundreds of holes).
    """
    return "chain_partial" if max_legs is not None else "chain_done"


def main():
    if "--selftest" in sys.argv[1:]:
        sys.exit(selftest())
    args = [a for a in sys.argv[1:]]
    only = None
    for a in list(args):
        if a.startswith("--only"):
            only = a.split("=", 1)[1] if "=" in a else None
            args.remove(a)
            if only is None:
                # r1428: `--only a,b --round 1` used to pop args[0], which is `--round`
                # when the flag is written first -- the run then died with "unknown
                # leg(s): ['--round']" and nothing said the flag form was the problem.
                only = args.pop(0) if args else ""
                if only.startswith("--"):
                    print("refusing: --only needs its leg list attached; write "
                          "--only=a,b (or put --only last). Got %r instead." % (only,))
                    sys.exit(2)
    # r2417: a full chain takes 20-30 min while a round window is 10, so resume could
    # never fire (it needs a full-chain chain_start that no window can host -- r2416).
    # --max-legs K starts a real full-chain run and stops after K legs: the journal
    # keeps the live LEGS length (no JOURNAL_N_DIFFERS lie) plus an explicit max_legs
    # field, and the run closes with chain_partial, never chain_done -- a truncated
    # run must not be readable as a completed one.
    max_legs = None
    for a in list(args):
        if a.startswith("--max-legs"):
            args.remove(a)
            raw = a.split("=", 1)[1] if "=" in a else (args.pop(0) if args else "")
            if not str(raw).isdigit() or int(raw) <= 0:
                print("refusing: --max-legs needs a positive integer (got %r)." % (raw,))
                sys.exit(2)
            max_legs = int(raw)
    # r1343: `--all` used to be swallowed as the round number, so a chain run that way
    # wrote results/_r--allbmc_s6_chain.json (three such junk names are committed:
    # _r--all, _r--round, and _rrun). A flag is not an identity: take the round from
    # --round N / the first bare number, and refuse to invent a filename for anything
    # else instead of guessing.
    round_no = "0"
    for a in list(args):
        if a.startswith("--round"):
            args.remove(a)
            round_no = a.split("=", 1)[1] if "=" in a else (args.pop(0) if args else "")
        elif a == "--all":
            args.remove(a)
    if args:
        round_no = args[0]
    if round_no == "0":
        # `--all` is a legitimate "run every leg" call, but it says nothing about which
        # round this is: name the record after this machine's own state instead of "0".
        try:
            with open("state-bm-c.json", encoding="utf-8") as f:
                round_no = str(json.load(f).get("round_no") or "0")
        except Exception:
            pass
    if not str(round_no).isdigit():
        print("refusing: round number must be numeric (got %r); "
              "use --round N --all/--only ... so the chain record is not named after a flag"
              % (round_no,))
        sys.exit(2)
    legs = LEGS
    if only is not None:
        want = [w.strip() for w in only.split(",") if w.strip()]
        legs = [t for t in LEGS if t[0] in want]
        missing = sorted(set(want) - {t[0] for t in legs})
        if missing:
            print(f"unknown leg(s): {missing}; known={[t[0] for t in LEGS]}")
            sys.exit(2)
    total_n = len(legs)
    if max_legs is not None:
        if max_legs >= total_n:
            print("note: --max-legs %d >= the %d legs in scope; running all of them"
                  % (max_legs, total_n))
            max_legs = None
        else:
            legs = legs[:max_legs]
    ppath = progress_path()
    progress_append(ppath, {"ts": datetime.now().isoformat(timespec="seconds"),
                            "event": "chain_start", "round": round_no,
                            "only": only, "n_legs": total_n,
                            "max_legs": max_legs})
    out = []
    for i, (name, cmd, *rest) in enumerate(legs, start=1):
        rec = run_leg(name, cmd, *rest)
        out.append(rec)
        progress_append(ppath, {"ts": datetime.now().isoformat(timespec="seconds"),
                                "event": "leg_done", "round": round_no,
                                "i": i, "n": total_n, "leg": name,
                                "rc": rec["rc"],
                                "elapsed_sec": rec["elapsed_sec"]})

    scope = only
    if max_legs is not None:
        scope = (only + "," if only else "") + "max-legs%d" % max_legs
    path = chain_record_path(round_no, scope)
    # r1343: an interrupted json.dump leaves a one-byte record behind
    # (results/_r1314bmc_s6_chain.json carries 161 bytes from a one-leg run, and the
    # 12:47 record from r1337 is a three-leg fragment). Write beside the target and
    # rename, so a record on disk is either the whole chain or the previous one.
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    bad = [o for o in out if o["rc"] != 0]
    progress_append(ppath, {"ts": datetime.now().isoformat(timespec="seconds"),
                            "event": closing_event(max_legs),
                            "round": round_no,
                            "n_legs": len(out),
                            "legs_in_scope": total_n,
                            "max_legs": max_legs,
                            "nonzero": [o["leg"] for o in bad]})
    if max_legs is not None:
        print(f"chain: {len(out)-len(bad)}/{len(out)} rc0 (partial: {len(out)}/{total_n} "
              f"legs of the live table) -> {path} "
              f"({datetime.now().isoformat(timespec='seconds')})")
    if bad:
        print("NONZERO: " + ", ".join(f"{o['leg']}={o['rc']}" for o in bad))


if __name__ == "__main__":
    main()
