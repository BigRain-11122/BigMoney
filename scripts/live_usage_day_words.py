"""The CEO one-pager says 今日 while its own numbers were priced on another bar.

r1669..r1671 taught this question to the etf book page (`scripts/live_book_day_words.py`):
count the today-words a reader can actually see, then read every printed date against the
field its sentence quotes. That page is not the only paper the CEO opens. `docs/live_usage/
LIVE-*.md` prints **今日 +¥0（对比 2026-11-13）** on a Saturday: the reader's day has had no
session, and the number belongs to 2026-11-13. The same audit, on the second paper, is this
module.

Two questions, and they are not the same question:

  * **the date claim** -- "the sentence names a day; is that day the one the field carries?"
    Reuses `live_book_day_words._date_claims` verbatim (r1375 family: one implementation,
    two readers -- a second copy of the matcher is the defect that never gets fixed twice);
  * **the day word** -- "this sentence uses 今天/今日 to assert today's number; is the page's
    own day the day that number was priced on?" Only *value-claiming* today-words are
    judged. "今日尚未有 bar" and "今日 09:15 起随源点亮" are the honest forms -- they say the
    reader's day has nothing yet -- and are counted as honest, never as offenders.

Verdicts, none of which is interchangeable:

  * PRINTED_DATES_AGREE      -- every printed date matches its field and no today-word borrows
                                a day it does not have;
  * PRINTED_DATE_MISMATCH    -- a printed date disagrees with the field its sentence quotes;
  * DAY_WORD_ON_STALE_PAGE   -- a today-word asserts a number that was priced on another bar
                                (named with both days);
  * PRINTED_SELF_DATED       -- dates are present but some are unmapped/unverifiable: not
                                green, the audit simply cannot say;
  * PRINTED_BUT_UNANCHORED   -- the paper carries day words the rules cannot read at all;
  * UNVERIFIED_PRINTED_FACE  -- the paper could not be read ("could not check" is never clean).

Exit codes: 0 green, 1 a named debt, 2 the artifact cannot be read.

Usage:
    python scripts/live_usage_day_words.py run
    python scripts/live_usage_day_words.py check
    python scripts/live_usage_day_words.py --selftest
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

# r1812: this guard prints the page's own lines back as evidence, and the CEO paper carries
# the yen sign (U+00A5), which the ANSI code page on this host (GBK) cannot encode -- the audit
# then died with UnicodeEncodeError instead of naming the debt (the failure the chain runner
# hit at r1578). An unprintable character is never a reason to lose the verdict.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from scripts import live_book_day_words as LBW  # noqa: E402  (shared matcher, one copy)

JSON_FACE = os.path.join(ROOT, "docs", "live_usage", "LIVE-latest.json")
PAGE_FACE = os.path.join(ROOT, "docs", "live_usage", "LIVE-latest.md")
FACE = os.path.join(ROOT, "results", "live_usage_day_words.json")

_D = r"(20\d{2}-\d{2}-\d{2})"
# Each rule anchors one sentence of this page to the field that issued it. A printed date no
# rule claims stays `unmapped` and blocks the green (r1671: unmapped is a debt, not a pass).
CLAIM_RULES = [
    (re.compile(r"^# CEO 实盘使用一页纸 · " + _D), ["day"]),
    (re.compile(r"自动生成 " + _D), ["generated"]),
    (re.compile(r"最后必须已有 bar 的会话是 \*\*" + _D + r"\*\*"), ["freshness.expected_bar"]),
    (re.compile(r"⑥ ETF 复合书：截至 \*\*" + _D + r"\*\*"), ["etf_book.last_bar"]),
    (re.compile(r"③ 风险带（zt 四面板）：截至 \*\*" + _D + r"\*\*"), ["risk_tape.cutoff"]),
    (re.compile(r"① 市场政体态：截至 \*\*" + _D + r"\*\*"), ["market.asof"]),
    (re.compile(r"定价面板尾 bar：\*\*" + _D + r"\*\*"), ["freshness.book_panel_last_bar"]),
    (re.compile(r"当前政体态：RED\*\*.*· asof " + _D), ["market.asof"]),
    (re.compile(r"`RED_COOL`（asof " + _D + r"）"), ["market.clock_asof"]),
    (re.compile(r"截止 " + _D + " · 涨停池"), ["risk_tape.cutoff"]),
    (re.compile(r"杀跌日（bar " + _D + r"）"), ["risk_tape.cutoff"]),
    (re.compile(r"较 " + _D + " 收盘"), ["freshness.expected_bar"]),

    # r2636: the section-0 pending-lanes sentence names the lane board's own expected
    # bar (ceo_live_usage prints dl.expected) and no rule read it -- so every morning
    # with a pending lane the page carried one date nobody could check and this leg
    # read rc1 while the date was in fact the expected bar. Mapping debt, not content.
    (re.compile(r"最后落盘的那一天，不是 " + _D), ["freshness.expected_bar"]),
    # r2760: the 5-position capacity block speaks about the ticket's own bar and used to say
    # 今天 instead, so two lines of the CEO page were days no rule could read
    # (PRINTED_BUT_UNANCHORED). Both sentences now print the bar the order was sized on;
    # that field is etf_order.bar -- the face that produced the money, not the reader's day.
    (re.compile(r"把\*\*" + _D + r"\*\* 这张单放上去"), ["etf_order.bar"]),
    (re.compile(r"不当\*\*" + _D + r"\*\* 这天的下限"), ["etf_order.bar"]),
    # r2760: four provenance lines print their producer's generated/cutoff pair and no rule
    # claimed either date, so once the day-word defect above was fixed this face fell through
    # to PRINTED_SELF_DATED (8 unmapped dates). Each rule names the page field carrying that
    # same pair -- the file name in the sentence is what makes the match unambiguous.
    (re.compile(r"出处：`results/etf_book_live5_capacity_quantiles\.json`（.*?generated " + _D
                + r".*?cutoff " + _D),
     ["etf_live5_capacity_days.generated", "etf_live5_capacity_days.evidence_cutoff"]),
    (re.compile(r"出处：`results/etf_book_card12_capacity_toll\.json`（.*?generated " + _D
                + r".*?cutoff " + _D),
     ["etf_card_capital.generated", "etf_card_capital.evidence_cutoff"]),
    (re.compile(r"出处：`results/capital_two_legs\.json`（.*?generated " + _D
                + r".*?cutoff " + _D),
     ["capital_two_legs.generated", "capital_two_legs.evidence_cutoff"]),
    (re.compile(r"出处：`results/etf_book_dca_money_weighted\.json`（generated " + _D
                + r".*?cutoff " + _D),
     ["etf_dca.generated", "etf_dca.evidence_cutoff"]),
    # r2771: the split-fill provenance line prints the face's own cutoff. Without a rule
    # that date is a day nobody can check (r2475: a printed date with no rule is debt,
    # not prose) -- the file name is what makes the match unambiguous.
    (re.compile(r"出处：`results/etf_book_split_fill\.json`（口径 " + _D),
     ["etf_split_fill.evidence_cutoff"]),
    # r2772: the preflight block's provenance line prints the gate's own generation stamp.
    # The two sentences it introduces used to say 今天 with no rule behind them; they now
    # say 这一版 and this rule pins the one date the block actually speaks about -- the
    # gate's `generated`, which is re-stamped every chain run by construction.
    (re.compile(r"出处：`results/etf_book_preflight\.json`（.*?生成 " + _D),
     ["etf_preflight.generated"]),
    (re.compile(r"张带日期的面里最新 " + _D + "、最旧 " + _D),
     ["etf_preflight.spread.newest", "etf_preflight.spread.oldest"]),
    (re.compile(r"今日 [+\-−]?¥[\d,]+（对比 " + _D + r"）"), ["rollup.day_prior"]),
    # r1929: the idle-cash line prints the repo vehicle's own window (two dates from one
    # other face), so the rule claims both dates in one match -- mapping only the prose
    # date would leave the second one unmapped and the line red (r1912 family).
    (re.compile(r"车 [\d.]+%/年（窗口 " + _D + "→" + _D + r"）"),
     ["paper_cash.vehicle.window_start", "paper_cash.vehicle.window_end"]),
    (re.compile(r"\*\*账本\*\*：" + _D + " 播种"), ["etf_book.first_bar"]),
    (re.compile(r"\*\*账本\*\*：2026-10-23 播种 → " + _D), ["etf_book.last_bar"]),
    (re.compile(r"top-10 名义持仓.*?证据截至 " + _D), ["national_team.s2_evidence_cutoff"]),
    (re.compile(r"EXODUS 段：.*?证据截至 " + _D), ["national_team.s3_evidence_cutoff"]),
    (re.compile(r"日历在册最后一日 " + _D), ["freshness.calendar_last"]),
    (re.compile(r"结论：全部面都追到 " + _D), ["freshness.expected_bar"]),
    (re.compile(r"（as_of " + _D + "·RESEARCH_READOUT"), ["recommendation.as_of"]),
    (re.compile(r"入场 " + _D + "·单边换手"), ["recommendation.entry_date"]),
    # r2407: the "forward clock has not started" sentence names two days of its own -- the
    # bar the roster was fired on and the panel's own as_of -- and both come from the track
    # face this page already carries. With no rule the line stayed unmapped and kept the
    # audit red on every morning the roster regenerated; the dates are those two fields,
    # in print order.
    (re.compile(r"前向时钟还没开始\*\*：它是规则在 \*\*" + _D + r"\*\* 这个 bar 上"
                r"发射的那一代，而面板最后一根 bar 就是它自己的 as_of（" + _D + r"）"),
     ["recommendation.track.firing_bar", "recommendation.track.cutoff"]),
    (re.compile(r"账本 \d+ 名 · k [\d.]+ · vol_target [\d.]+% · 决策 bar " + _D),
     ["book_identity.ledger.bar"]),
    (re.compile(r"执行单 \d+ 名 · k [\d.]+ · beta_target [\d.]+ · 决策 bar " + _D),
     ["book_identity.ticket.bar"]),
    (re.compile(r"未定稿 bar：" + _D), ["etf_book.provisional_bars[0]"]),
    # r1812: section 6's "next look" sentence and section 7's withdrawal provenance were
    # printed without a rule, so the audit could only say "cannot read that day" (2 lines).
    # Both name the face that issued them, so they are claimable rather than exempt: the
    # decision bar is the ledger's own bar, and section 7 stamps the carry face's
    # decided/source_generated pair.
    (re.compile(r"上一次决策 bar " + _D), ["book_identity.ledger.bar"]),
    (re.compile(r"WITHDRAW_FROM_TICKET`?（" + _D), ["carry_book.decided"]),
    # Engine files and provenance lines print the ticket's own date (its file name) beside the
    # bar the sentence is about, so the rule has to claim BOTH dates in one match -- a rule
    # that maps only the prose date leaves the file-name date unmapped and the line still red.
    (re.compile(r"换仓差量面（`results/etf_book_order/TICKET-" + _D + r"\.json`·bar " + _D),
     ["etf_order.bar", "etf_order.delta.current_bar"]),
    # r1912: section 6's provenance line carries two dates of its own (the face's write
    # stamp and its cutoff) and no rule read either -- the chain leg went red the first
    # morning after that line was added, with every other claim on the page green. Both
    # dates come from fields the page already holds, so this is a mapping debt, not a
    # content defect.
    (re.compile(r"etf_book_idle_cash\.json`?｜generated " + _D + r"T[\d:+]+｜cutoff " + _D),
     ["idle_cash.source_generated", "idle_cash.evidence_cutoff"]),
    (re.compile(r"idx_fut_carry_open_capital\.json`?｜generated " + _D +
                r"T[\d:+]*(?:[+\-]\d{2}:\d{2})?｜cutoff " + _D),
     ["carry_book.source_generated", "carry_book.evidence_cutoff"]),
    # r2403: ⑪'s basis bridge prints the frames face's own stamp beside the book's, and the
    # cash face's provenance sits in ⑦; both dates on each line come from fields the page
    # already holds (r1912 family: a provenance line nobody mapped is a debt, not a pass).
    (re.compile(r"basis_timing_frames/FRAMES\.json`?｜generated " + _D +
                r"T[\d:+]*(?:[+\-]\d{2}:\d{2})?｜cutoff " + _D),
     ["answer_book.frame_bridge_generated", "answer_book.frame_bridge_cutoff"]),
    (re.compile(r"basis_timing_cash/CASH\.json`?｜generated " + _D +
                r"T[\d:+]*(?:[+\-]\d{2}:\d{2})?｜cutoff " + _D),
     ["carry_cash_leg.source_generated", "carry_cash_leg.evidence_cutoff"]),
    # r2403: ⑨'s lag sentence stamps the cushion face's cutoff against the book's own bar;
    # both are printed from fields the page already carries.
    (re.compile(r"本面截止 " + _D + r" 落后本书 " + _D),
     ["cb_sleeve_today.cutoff", "etf_book.last_bar"]),
    # r2569: ⑨b quotes the mix face's grid -- its reading window (first/last) and the two
    # panel cutoffs it was walked on, plus the provenance line's own cutoff/generated pair.
    # Every one of the six dates is a field the page already carries; a sentence with no
    # rule is a mapping debt, not a pass (r1471/r2475 family).
    (re.compile(r"读数窗口：" + _D + r"~" + _D + r" 共 \d+ 期（20 日持有期·残差面板 "
                + _D + r"、ETF 面板 " + _D),
     ["book_mix.first", "book_mix.last", "book_mix.resid_cutoff", "book_mix.etf_cutoff"]),
    (re.compile(r"book_mix_resid_etf\.json`?｜cutoff " + _D + r"｜generated " + _D + r"T"),
     ["book_mix.cutoff", "book_mix.generated"]),
    # r2569: the bias sentence now stamps the universe it is describing (r2475: a today-word
    # with no date is a debt; naming the panel sessions is the fix, both fields are on the page).
    (re.compile(r"两边的票池都是\*\*今天（残差 " + _D + r"、ETF " + _D + r"）还挂牌\*\*"),
     ["book_mix.resid_cutoff", "book_mix.etf_cutoff"]),
    # r2466: r2403 mapped ⑥'s "（本场 <D>）" to freshness.expected_bar, on the reading that
    # the session it names is the book's own bar. r2406 then added the two-date rule below,
    # which claims BOTH dates of that same sentence against the premium face's own fields --
    # so the second date was claimed twice, once correctly (as_of) and once against the page's
    # yardstick. On a day the premium face sits a bar behind the panel (2026-12-04 page, face
    # 2026-12-03) the two readings disagree and the leg printed a mismatch that was really two
    # rules arguing. The sentence owns exactly one pair of dates; the r2406 rule reads both.
    # r2403: ③'s previous-generation line stamps three dates of its own (published /
    # in / out) and every one of them is a field on the track record it quotes.
    (re.compile(r"上一代名单（" + _D + r" 发布）的前向实绩\*\*：" + _D + r" 进、" + _D + r" 出"),
     ["recommendation.track_previous.about",
      "recommendation.track_previous.entry_bar",
      "recommendation.track_previous.cutoff"]),
    # r2122: the 8 % dial block prints its own write stamp and its bar in one provenance
    # line (r1781: a cross-script section must stamp itself). Both dates come from fields
    # the page already holds, so this is a mapping rule, not a content change.
    (re.compile(r"carry_risk_dial_vs_book\.json`?（generated " + _D + r"T[\d:+]+·cutoff " + _D),
     ["carry_dial.generated", "carry_dial.cutoff"]),
    # r2122: section ⓪ is the first thing a reader is told to look at ("先读这个"), and 20 of
    # its dates were unclaimed -- the lane rows' own tails, the sessions they owe, and the
    # conclusion sentence that names the reference day twice.  The tail is a field on the lane
    # row (mapped by lane name); the owed days are the official calendar's sessions between
    # that tail and the reference day, so they are classified by _unmapped_classifier rather
    # than passed (a date that quietly joins the green bucket is the r1671 defect).
    (re.compile(r"`(?P<lane>[A-Za-z0-9_]+)`（属主 [^·]+·尾 " + _D),
     ["data_lanes.rows[lane={lane}].tail"]),
    (re.compile(r"结论：本页\*\*不是\*\* " + _D + r" 收盘后的读数.{0,220}?读成 " + _D),
     ["freshness.expected_bar", "freshness.expected_bar"]),
    # r2122: the permission block (r2121) printed the lot bar, the elected receipt's cutoff
    # and its provenance without rules -- a reader could not check any of the three dates.
    (re.compile(r"整手面在 " + _D + r" 读 \*\*"), ["etf_permission.lot_bar"]),
    (re.compile(r"哪张回执说话：\*\*[^*]+\*\*（cutoff " + _D + r"）"),
     ["etf_permission.permission_cutoff"]),
    (re.compile(r"etf_book_permission_vs_size\.json`?（generated " + _D + r"T[\d:+]+·cutoff " + _D),
     ["etf_permission.generated", "etf_permission.cutoff"]),
    # r2717: these three sentences print the ticket's own bar on the right-hand side -- the
    # producer formats eo["bar"] for the second date. The first date is the account's mark bar
    # ("账面零成交" / "账上那本") or its holdings bar ("账面持仓 bar"). Claiming declaration_bar
    # (the bar of the last declaration, which by design lags) called a correct page a liar on
    # the first day the two differ -- r2475: a claim must name the field that issued the date.
    (re.compile(r"（" + _D + r" → " + _D + r"，账面零成交）"),
     ["etf_order.delta.mark_account_bar", "etf_order.bar"]),
    (re.compile(r"账上那本按 " + _D + r" 的价、票面按 " + _D + r" 的价"),
     ["etf_order.delta.mark_account_bar", "etf_order.bar"]),
    (re.compile(r"账面持仓 bar " + _D + r" → 票面 bar " + _D),
     ["etf_order.delta.current_bar", "etf_order.bar"]),
    # r1925: this line started stamping its own build time last round (the timing face
    # learned to say when it was written), and the rule still claimed only the cutoff -- so
    # the build stamp printed as a date no rule could read.
    (re.compile(r"idx_fut_basis_timing\.json`?｜cutoff " + _D + r"｜generated " + _D + r"T"),
     ["carry_timing.evidence_cutoff", "carry_timing.source_generated"]),
    # r1299: the timing sentence now names the bar it read (instead of a bare 「今天」), so the
    # date it prints must resolve to the field behind it -- otherwise naming the bar turns one
    # false red into one foreign date.
    (re.compile(r"在 " + _D + r" 那根 bar 上\*\*四个品种都不在带内\*\*"),
     ["carry_timing.evidence_cutoff"]),
    # r1310: r1779/r1787 put the ticket, the withdrawal decision and the "today's action"
    # block on the page but taught no rule to read their dates -- 19 printed dates stayed
    # unmapped and the face could never be green (the "permanent red" family, r1789: a report
    # that is always red teaches readers to treat real defects as background noise). Every
    # rule below names a field that already exists on the page's own JSON; the file-name
    # dates sitting in the same lines are identifiers, sorted by _unmapped_classifier.
    (re.compile(r"照做版执行单\*\*（决策 bar " + _D), ["etf_order.decision_bar"]),
    # r1870: this rule used to be a bare `（generated <D>T`, so it also claimed the PRE2020
    # provenance line ("etf_book_pre2020.json（generated 2026-11-19T16:16:49…）") and compared
    # that paper's stamp against the ticket's. It only ever passed because both were written
    # on the same day; the first day the ticket was regenerated later than that face
    # (2026-11-20 08:06 vs 11-19 16:16) the page went red for a line about a different face.
    # Anchor the rule to the ticket's own file name; the pre2020 twin has its own rule below.
    (re.compile(r"TICKET-\d{4}-\d{2}-\d{2}\.json`（generated " + _D + r"T"),
     ["etf_order.generated"]),
    (re.compile(r"etf_book_order[^·]*·cutoff " + _D), ["etf_order.bar"]),
    (re.compile(r"今天读数 \*\*[\d.]+%\*\*（最紧的一席 [^）]*·盘口 " + _D + r"）"),
     ["etf_capacity.session"]),
    (re.compile(r"倒过来读：" + _D + r" 这个成交额下"), ["etf_capacity.session"]),
    # r1870: the new admission paragraph prints four days, and each names the field that
    # issued it -- an extra "bare date" on the page is a debt, not a decoration (r1671).
    (re.compile(r"（算到 " + _D + r"）"),
     ["etf_order.admission.years.evidence_cutoff"]),
    (re.compile(r"（从 " + _D + r" 这条曲线逐年读出"),
     ["etf_order.admission.years.money_base"]),
    (re.compile(r"块内最差的拒绝 " + _D),
     ["etf_order.admission.block.A1.worst.start"]),
    (re.compile(r"样本外窗口固定在 " + _D),
     ["etf_order.admission.years.oos_start"]),
    (re.compile(r"最近一笔 [\d.]+%（" + _D + r"）"),
     ["etf_order.cash_leg.bands.spot.as_of"]),
    # r2717: these three shapes were each declared twice (here and in the ticket block above,
    # which now names mark_account_bar/current_bar -> etf_order.bar). Two rules for one
    # sentence do not give two pieces of evidence -- they gave each printed date two claims,
    # so one wrong pair read as two mismatches and the right pair could never be seen to win.
    # The rules above are the single copy; this block keeps only what is not declared there.
    (re.compile(r"换仓差量面[^）]*·bar " + _D), ["etf_order.delta.current_bar"]),
    (re.compile(r"上一次决策 bar " + _D), ["etf_order.book_decided_bar"]),
    (re.compile(r"WITHDRAW_FROM_TICKET`（" + _D), ["carry_book.decided"]),
    (re.compile(r"idx_fut_carry_open_capital\.json`｜generated " + _D + r"T"),
     ["carry_book.source_generated"]),
    (re.compile(r"｜cutoff " + _D + r"｜尺子"), ["carry_book.evidence_cutoff"]),
    (re.compile(r"在 " + _D + r" 那根 bar 上在带内"), ["carry_timing.evidence_cutoff"]),
    (re.compile(r"idx_fut_basis_timing\.json`｜cutoff " + _D),
     ["carry_timing.evidence_cutoff"]),
    # r1849: section 6's 「premium paid ... and TODAY 159655 sits at the dearest end of its own
    # year」 printed a bare today-word, so the audit could only say it could not read that day
    # (PRINTED_BUT_UNANCHORED, 1 line). The producer now stamps the premium face's own
    # ticket_session; the rule reads that field rather than the page day, because a premium
    # quoted on yesterday's IOPV snapshot is readable, not wrong (E685: match the date to the
    # face that issued the number).
    (re.compile(r"而且在 " + _D + r" 这一档"), ["etf_premium.ticket_session"]),
    # r1849: the punctuality ladder (「today or split it over a few days」) and the
    # NOTHING_OWED_TODAY sentence were both bare today-words on numbers measured on the
    # ticket's own bar. They now name that bar; the rule reads it back off the punctuality
    # face, because the sentence is a claim about the bar the ladder was priced on.
    (re.compile(r"在 " + _D + r" 这一档做"), ["etf_punctuality.evidence_cutoff"]),
    # r2370: the timing sentence in section 6 puts the timing face's panel day against this
    # page's own day -- two dates, two fields, both already on the JSON.
    (re.compile(r"时点面量的是 " + _D + r" 的面板，与这一页票面的 " + _D),
     ["carry_timing.evidence_cutoff", "day"]),
    # r2370: section 10d's holding-patient block prints a replay window (start~end) and two
    # provenance lines; every one of those dates is a field the page already carries.
    (re.compile(r"把同一张网放到 2020 年前那条路上重放（" + _D + r"~" + _D),
     ["holder_patience.pre2020.start", "holder_patience.pre2020.end"]),
    (re.compile(r"出处（2020 年前）：`results/etf_book_holder_patience_pre2020\.json`｜cutoff "
                + _D + r"｜generated " + _D),
     ["holder_patience.pre2020.cutoff", "holder_patience.pre2020.generated"]),
    (re.compile(r"出处：`results/etf_book_holder_patience\.json`｜cutoff " + _D + r"｜generated " + _D),
     ["holder_patience.cutoff", "holder_patience.generated"]),
    # r1849: with the last bare today-word gone the face named its real debt -- 20 printed
    # dates no rule claimed ("cannot check" is not "agrees", so the page could never be green:
    # the permanent-red family, r1789). Each rule below maps a sentence to the field the page
    # already carries for it; none of them widens a tolerance or skips a date.
    (re.compile(r"上次换仓 " + _D + r" · \*\*欠 \d+ 次调仓\*\*（最近该换的是 " + _D),
     ["recommendation.entry_date", "freshness.monthly[0].dues[0]"]),
    (re.compile(r"下一个月首交易日（" + _D + r"）已经过去"),
     ["freshness.monthly[0].dues[0]"]),
    (re.compile(r"最新 1m bar " + _D), ["intraday.asof"]),
    (re.compile(r"bar " + _D + r" 15:00:00·lag"), ["intraday.asof"]),
    (re.compile(r"picks 面 as_of " + _D), ["recommendation.picks_asof"]),
    (re.compile(r"etf_book_pre2020\.json`（generated " + _D + r"T[\d:]+·cutoff " + _D),
     ["etf_book_periods.generated", "etf_book_periods.cutoff"]),
    (re.compile(r"滚仓面读的是 " + _D + r"，这张票面读的是 " + _D),
     ["etf_order.cash_roll.as_of", "etf_order.cash_roll.ticket_bar"]),
    # r1925: the roll block finally reaches the page (it used to refuse on any bar
    # mismatch), so its own dates have to resolve to the fields that issued them -- a
    # printed date no rule can read is a debt, not a decoration (r1671).
    # r2763: the deadline is no longer "the last decision bar" -- when that bar sits at or
    # behind the quote bar the block prints the next-bar deadline and the bar it came from,
    # so both dates now resolve to etf_order.cash_roll.deadline.*.
    (re.compile(r"滚哪一档\*\*：.*?" + _D + r" 到期；期限取下一根 bar（" + _D
                + r"）：票面上的上次决策 bar " + _D),
     ["etf_order.cash_roll.matures", "etf_order.cash_roll.deadline.date",
      "etf_order.cash_roll.deadline.book_decided_at"]),
    (re.compile(r"滚哪一档\*\*：.*?" + _D + r" 到期；" + _D + r" 的决策 bar 用得上钱"),
     ["etf_order.cash_roll.matures", "etf_order.cash_roll.deadline.date"]),
    (re.compile(r"etf_book_cash_roll_today\.json`（本位 bar " + _D + r"·决策日 " + _D + r"）"),
     ["etf_order.cash_roll.as_of", "etf_order.cash_roll.decision_date"]),
    (re.compile(r"按 " + _D + r" 的收盘报价"),
     ["etf_order.cash_roll.quote_lag.quote_bar"]),
    (re.compile(r"这张面读到的是 \*\*" + _D + r"\*\* 的报价，票面 bar 是 \*\*" + _D + r"\*\*"),
     ["etf_order.cash_roll.quote_lag.quote_bar", "etf_order.cash_roll.quote_lag.ticket_bar"]),
    (re.compile(r"把账面拉到 " + _D + r" 的票面"), ["etf_order.bar"]),
    (re.compile(r"etf_book_do_or_wait\.json`（计价截止 " + _D),
     ["etf_punctuality.evidence_cutoff"]),
    (re.compile(r"换成日历日期就是 \*\*" + _D + r"\*\*"),
     ["etf_order.next_decision_face.date"]),
    # r2764: when the official calendar runs out (it carries published years only) the
    # next-decision block answers with a published projection instead of "今天不印". Both
    # printed dates are fields on this page's own JSON: the tail the face read, and the
    # estimate it signed. The estimate is claimable precisely because it is declared one.
    (re.compile(r"换成日历日期：官方日历只到 " + _D + r"，之后还差 \d+ 个交易日；.*?"
                r"推算\*\*最早 " + _D + r"\*\*"),
     ["etf_order.next_decision_face.calendar_last",
      "etf_order.next_decision_face.projection.date"]),
    # r2717: this sentence prints the capacity face's session and then THIS PAGE's ticket bar
    # (the producer formats _cap["session"] and eo["bar"]). It used to claim
    # etf_capacity_at_size.bar for the right-hand date, a face that is not the one the
    # sentence quotes -- the same defect, one sentence over. The 同规模 variant names its own
    # face (etf_capacity_at_size.bar) and must therefore come first, because the generic
    # pattern matches inside it.
    (re.compile(r"同规模容量面量的是 " + _D + r" 的盘口，与这一页票面的 " + _D),
     ["etf_capacity_at_size.bar", "etf_order.bar"]),
    # r2766 bm-c: the generic pattern matched INSIDE the 同规模 sentence, so the same two
    # dates were claimed twice -- once by the face that issued them and once by
    # `etf_capacity.session`.  While both faces stood on the same day the duplicate read
    # "ok" and nobody saw it; the day the two faces split, the page grew a mismatch that
    # was really one sentence checked against the wrong paper.  The lookbehind keeps the
    # specific rule the only one that reads that line (the comment above always said the
    # specific one has to win; now the regex enforces it).
    (re.compile(r"(?<!同规模)容量面量的是 " + _D + r" 的盘口，与这一页票面的 " + _D),
     ["etf_capacity.session", "etf_order.bar"]),
    # r2766 bm-c: ⑥'s "how much can the five seats absorb" line has a no-number form when
    # the capacity-days face is on another session than the ticket.  Both printed days are
    # fields this page's own JSON carries (the face's cutoff and the ticket's bar), so the
    # line is checkable instead of debt (r2475: name the field that issued the date).
    (re.compile(r"\*\*这本书的 5 个位置能吸收多少钱\*\*：容量日口径面量的是 " + _D
                + r" 的日子，与这一页票面的 " + _D),
     ["etf_live5_capacity_days.evidence_cutoff", "etf_order.bar"]),
    # r2717: two section-6 sentences printed dated evidence with no rule at all (the unmapped
    # bucket is a debt, not a decoration, r1671). Each date is named by the field its sentence
    # quotes: the cash-roll "no tenor ... on X ... on or before Y" prints the quote day and the
    # ticket's decision day; the open-gap line prints that face's own cutoff and this page's
    # ticket bar.
    (re.compile(r"no tenor has a quote on " + _D + r" that matures on or before " + _D),
     ["etf_order.cash_roll.as_of", "etf_order.cash_roll.decision_date"]),
    (re.compile(r"开盘间隔面量的是 " + _D + r" 的数据，与这一页票面的 " + _D),
     ["etf_open_gap.evidence_cutoff", "etf_order.bar"]),
    (re.compile(r"idx_fut_carry_margin\.json`｜generated " + _D + r"T[\d:+]+｜cutoff " + _D),
     ["carry_margin.source_generated", "carry_margin.evidence_cutoff"]),
    (re.compile(r"idx_fut_carry_risk\.json`｜generated " + _D + r"T[\d:+]+｜cutoff " + _D),
     ["carry_roll_cost.source_generated", "carry_roll_cost.evidence_cutoff"]),
    (re.compile(r"futures_book_marks\.json`｜generated " + _D + r"T[\d:+]+｜cutoff " + _D),
     ["carry_marks.source_generated", "carry_marks.evidence_cutoff"]),
    # r1871: the capacity-by-year line is the only place on the page where a bar date and a
    # year share a sentence, and the boundary line ends on the face's own cutoff. Both are
    # read off the ticket block the same page prints, so the rule maps to that block.
    (re.compile(_D + r" 这根 bar 装 [\d,]+ 元"), ["etf_order.admission.capacity.latest.bar"]),
    (re.compile(r"ADV 是那一年自己的 20 根中位；算到 " + _D),
     ["etf_order.admission.capacity.evidence_cutoff"]),
    # r1893: the "do not wait for a sharper ruler" block prints the face's cutoff and its
    # producing stamp. Both are fields on this page's own JSON, so the block is claimable
    # instead of adding two more unchecked dates (r1671: a new bare date is a debt).
    (re.compile(r"面到 " + _D + r"）：把尺子从"),
     ["precision_wait.evidence_cutoff"]),
    (re.compile(r"etf_book_target_price\.py`?·" + _D + r"T"),
     ["precision_wait.generated"]),
    # r1893: the supply board prints one row per lane plus its read clock.  Twelve of the
    # twenty dates the audit could not place were these rows -- the lane table is keyed by
    # name on this page's own JSON, so the rule asks for the lane, never for row 0 (an order
    # change would otherwise read a different lane's tail and nobody would notice).
    (re.compile(r"车道板读数（" + _D + r" \d{2}:\d{2} 读自"), ["data_lanes.as_of"]),
    (re.compile(r"参照日 " + _D), ["data_lanes.expected"]),
    (re.compile(r"- `(?P<lane>[a-z_0-9]+)`（属主 [^·]+·尾 " + _D +
                r"·欠 \d+ 个会话：" + _D + r"）"),
     ["data_lanes.rows[lane={lane}].tail",
      "data_lanes.rows[lane={lane}].missing_days[0]"]),
    # r1907: r1900 put the book's own seed capital into money on the page, which introduced one
    # more bare date ("1,000,000 元 · 2026-10-23 起"). It is the ledger's own seed bar, a field
    # this page's JSON carries (`etf_book.seed_bar`), so it is claimable like every other date
    # here rather than a debt the audit has to keep naming.
    (re.compile(r"账本自己的播种资本 [\d,]+ 元 · " + _D + r" 起"),
     ["etf_book.seed_bar"]),
    # r1893 (second batch): the rest of the unchecked dates on this page, each one naming a
    # field the page's own JSON already carries. Written after the first-ever drive of this
    # leg showed 20 dates no rule could place -- a face that is always red teaches readers to
    # treat real defects as noise (r1789), so the debt gets paid down, not annotated.
    (re.compile(r"这份名单这段到底赚了多少\*\*：" + _D + r" 进、" + _D + r" 出"),
     ["recommendation.track.entry_bar", "recommendation.track.cutoff"]),
    (re.compile(r"检查面 generated " + _D + r"T"),
     ["etf_order.input_order.generated"]),
    (re.compile(r"边界：算到 " + _D + r"，面生成于 " + _D + r"T"),
     ["etf_entry_price.cutoff", "etf_entry_price.generated"]),
    (re.compile(r"（盘口 " + _D + r"·计价截止 " + _D + r"）"),
     ["etf_capacity.session", "etf_capacity.evidence_cutoff"]),
    (re.compile(r"最老的那根停在 " + _D),
     ["futures_panel.oldest_dead.last_bar"]),
    (re.compile(r"面板日 " + _D + r"｜活跃窗自 " + _D + r" 起.*?·" + _D +
                r"T.*?｜generated " + _D + r"T.*?｜cutoff " + _D),
     ["futures_panel.panel_date", "futures_panel.window_cut",
      "futures_panel.writer_generated", "futures_panel.source_generated",
      "futures_panel.evidence_cutoff"]),
    (re.compile(r"盘面最早一根（" + _D + r"）"),
     ["futures_gaps.panel_first_bar"]),
    (re.compile(r"futures_panel_gaps\.json`｜generated " + _D +
                r"T[\d:+]+｜cutoff " + _D + r"｜探针沿自 " + _D + r"T"),
     ["futures_gaps.source_generated", "futures_gaps.evidence_cutoff",
      "futures_gaps.carried_from"]),
    # r1937: r1933 put the substitution block on the page and its provenance line printed the
    # cutoff of a face that carries no `generated` stamp of its own. The date it does carry
    # (`evidence_cutoff`) is already on this page's JSON, so the line is claimable rather than
    # a permanent debt (r1671); the missing producer stamp stays a supply-side note until the
    # face writes one (r1781: a block that cannot self-stamp must say so, not print a guess).
    (re.compile(r"capital_substitution\.json`｜cutoff " + _D + r"｜generated 面未自带"),
     ["capital_substitution.evidence_cutoff"]),
    # r1939: the face now writes its own build stamp, so the same line carries two dates and
    # both are claimable against the page JSON. The legacy rule above stays for a page
    # rendered from an older face (yesterday's page must still be checkable).
    (re.compile(r"capital_substitution\.json`｜cutoff " + _D + r"｜generated " + _D + r"T[\d:+]+"),
     ["capital_substitution.evidence_cutoff", "capital_substitution.source_generated"]),
    # r1950: the sign-prior block prints the same two-part provenance line (face cutoff +
    # the face's own build stamp). Both dates live on this page's JSON already, so the line
    # is claimable; the no-stamp variant stays as a fallback for a page rendered from an
    # older face, exactly as the substitution pair above does.
    (re.compile(r"etf_sign_prior\.json`｜cutoff " + _D + r"｜generated 面未自带"),
     ["sign_prior.evidence_cutoff"]),
    (re.compile(r"etf_sign_prior\.json`｜cutoff " + _D + r"｜generated " + _D + r"T[\d:+]+"),
     ["sign_prior.evidence_cutoff", "sign_prior.source_generated"]),
    # r2173: the convertible book's three dated sentences. The rung line names the bar the lot
    # grid was priced on (the floor face's own `panel.last_bar`), and the two provenance lines
    # carry (cutoff, generated) -- every one of them is a field on this page's JSON, so a date
    # that drifts from its field reads as a mismatch rather than an untracked debt (r1671).
    (re.compile(r"这本书在 " + _D + r" 那根 bar 上读"),
     ["cb_book.panel_last_bar"]),
    (re.compile(r"cb_book_ticket_floor\.json`｜cutoff " + _D + r"｜generated " + _D),
     ["cb_book.floor.cutoff", "cb_book.floor.generated"]),
    (re.compile(r"cb_dual_low\.json`｜cutoff " + _D + r"｜generated " + _D),
     ["cb_book.cutoff", "cb_book.generated"]),
    # r2346: the rest of the 2026-12-01 page.  With the ⑩b/⑪ bare today-words removed at the
    # producer (r1849's pattern: name the bar instead of saying 今天), the undated debt went
    # to zero and these twenty dates were the whole remaining bill: every one of them is
    # printed by a sentence that already carries the field, so each is a mapping rule rather
    # than a content change (r1671: an unmapped date is a debt, not a decoration).  Rules are
    # anchored on the sentence's own words -- never on row order -- so a re-ordered page reads
    # as a mismatch instead of quietly checking a different line.
    (re.compile(r"上次换仓 " + _D + r" · \*\*在它的月度节律内\*\*"),
     ["freshness.monthly[0].cutoff"]),
    # r2406: the premium leg whose NAV is not provably this session's prints the two
    # dates it straddles; without a rule that pair was the page's last unmapped claim
    # ("cannot check" is a debt, r1671).  Each printed date names the field that
    # issued it -- if the sentence ever comes from a different leg the rule reads a
    # mismatch instead of quietly checking the wrong one.
    (re.compile(r"\*\*这句话的分母不是本场的净值\*\*：净值日期 " + _D
                + r"（本场 " + _D + r"）"),
     ["etf_premium_choice.stretched[0].nav_evidence.sina_nav_date",
      "etf_premium_choice.as_of"]),
    (re.compile(r"\*\*市场时钟\*\*：`[A-Z_]+`（asof " + _D + r"）"), ["market.clock_asof"]),
    # The kill-day read prints the bar it was judged on, then the two pools it refused to judge
    # from (they are one trading day apart).  Each date names its own field, so the refusal
    # stays checkable instead of being prose.
    (re.compile(r"读法（机械口径）：bar " + _D + r" \*\*未判\*\*"), ["risk_tape.cutoff"]),
    (re.compile(r"（涨停池 " + _D + r"、跌停池 " + _D + r"）"),
     ["risk_tape.kill_day_unavailable.zt_cutoff",
      "risk_tape.kill_day_unavailable.dtgc_cutoff"]),
    (re.compile(r"zt=" + _D + r"、zbgc=" + _D + r"、dtgc=" + _D + r"（[^）]*）、strong=" + _D),
     ["risk_tape.panels.zt.cutoff", "risk_tape.panels.zbgc.cutoff",
      "risk_tape.panels.dtgc.cutoff", "risk_tape.panels.strong.cutoff"]),
    # ③'s cadence sentence counts from the page's own reference bar -- that is the bar the
    # monthly grid has to be past, so the field it quotes is freshness.expected_bar.
    (re.compile(r"下一次换仓在 " + _D + r" 之后的下一个月首交易日"),
     ["freshness.expected_bar"]),
    (re.compile(r"book_pair_rebalance\.json`?｜cutoff " + _D + r"｜generated " + _D +
                r"T[\d:+]+｜窗口 " + _D + "~" + _D),
     ["pair_rebalance.cutoff", "pair_rebalance.generated",
      "pair_rebalance.bar_first", "pair_rebalance.bar_last"]),
    # ⑩ prints the label's own three days (the month-end it was read at, the bar it governs,
    # the next拍板日).  They are fields on the face, not free text.
    (re.compile(r"上一个月底（" + _D + r"）读到的标签 \*\*[a-z]+\*\*，它管到 " + _D +
                r"；下一次拍板 " + _D),
     ["cb_sleeve_today.decided_at", "cb_sleeve_today.applies_to",
      "cb_sleeve_today.next_decision_day"]),
    (re.compile(r"可转债市场转股溢价率中位数 \*\*[\d.]+%\*\*（" + _D + r"）"),
     ["cb_sleeve_today.premium_asof"]),
    (re.compile(r"book_pair_cushion_regime\.json`?｜cutoff " + _D + r"｜generated " + _D +
                r"T[\d:+]+｜窗口 " + _D + "~" + _D),
     ["cb_sleeve_today.cutoff", "cb_sleeve_today.generated",
      "cb_sleeve_today.window_first", "cb_sleeve_today.window_last_bar"]),
    # r2346 (second batch): the ⑩b/⑩c blocks.  Both print a face's own provenance plus the
    # bars it is describing, and every one of those days is a field on this page's JSON -- so
    # they are mapping rules, not content changes (r1671).  The ⑩c "position" sentence is the
    # one that matters to a reader: it names the bar it priced AND the bar of the worst
    # drawdown, which are two different days on 2026-12-01 (11-30 vs 11-26).
    (re.compile(r"book_pair_sleeve_turnover\.json`?｜cutoff " + _D + r"｜generated " + _D),
     ["sleeve_ruler_second_opinion.swap_step.cutoff",
      "sleeve_ruler_second_opinion.swap_step.generated"]),
    (re.compile(r"book_pair_sleeve_premium\.json`?｜cutoff " + _D + r"｜generated " + _D),
     ["sleeve_ruler_second_opinion.cutoff", "sleeve_ruler_second_opinion.generated"]),
    (re.compile(r"最后一根 bar（" + _D + r"）比自己的历史最高点低"),
     ["wallet_ride.today.last_bar"]),
    (re.compile(r"整窗最深的一次是 \*\*[-\d.]+%\*\*（" + _D + r"）"),
     ["wallet_ride.underwater.deepest_on"]),
    (re.compile(r"最长的一段连续 \*\*\d+ 根 bar（\d+ 天，" + _D + " → " + _D + r"）\*\*"),
     ["wallet_ride.underwater.longest_spell_from",
      "wallet_ride.underwater.longest_spell_to"]),
    (re.compile(r"这是 " + _D + "~" + _D + r" 一个窗口的"),
     ["wallet_ride.window.first", "wallet_ride.window.last"]),
    (re.compile(r"three_book_wallet_ride\.json`?｜cutoff " + _D + r"｜generated " + _D +
                r"T[\d:+]+｜窗口 " + _D + "~" + _D),
     ["wallet_ride.cutoff", "wallet_ride.generated",
      "wallet_ride.window.first", "wallet_ride.window.last"]),
    # The answer book prints its own face's provenance at the end of ⑪; that face IS this
    # page's `answer_book` block, so the two dates are readable here.
    (re.compile(r"bench_verdict_book\.json`?｜cutoff " + _D + r"｜generated " + _D),
     ["answer_book.cutoff", "answer_book.generated"]),
    # r2466: two sentences the page has printed for weeks with nobody reading their days.
    # ②'s "asof" is the cap face's own `priced_on`: the account books are deliberately a bar
    # behind the page (a cap is evaluated on settled bars), so the honest check is "does this
    # sentence quote the day that face carries", not "is it today". ③'s LAGGED row names the
    # minute-feed bar it holds, keyed by symbol (r1893 -- a re-ordered member table would
    # otherwise read a different member's day and still look green).
    (re.compile(r"注：该对账面按政体态 asof " + _D + r" 计价"),
     ["cap_vs_book.priced_on"]),
    (re.compile(r"(?P<sym>\d{6})：[\d.]+（[+\-]?[\d.]+%·LAGGED·bar " + _D),
     ["intraday.rows[symbol={sym}].latest_bar"]),
    # r2650: the same row prints under a second status word. `LAGGED` was claimed; `LIVE`
    # (a quote whose bar is the running session's) was not -- so the first morning the feed
    # lit up intraday, section ③ carried a date no rule could read and this leg went red
    # while the date was exactly `intraday.rows[].latest_bar`. Same field, same row.
    (re.compile(r"(?P<sym>\d{6})：[\d.]+（[+\-−]?[\d.]+%·LIVE·bar " + _D),
     ["intraday.rows[symbol={sym}].latest_bar"]),
    # r2510: ⑥'s forward-vs-cash block was published without mapping rules, so its own window
    # pair and its provenance stamp (4 printed dates) stayed unclaimed and the leg could never
    # be green. Both sentences quote fields this page already carries on `etf_book_vs_cash`,
    # so this is a mapping debt, not a content defect (r1912 family).
    (re.compile(r"同一段 \d+ 个 bar（" + _D + "→" + _D + r"）"),
     ["etf_book_vs_cash.first_bar", "etf_book_vs_cash.last_bar"]),
    (re.compile(r"etf_book_forward_vs_cash\.json`?（generated " + _D +
                r"T[\d:+]+·cutoff " + _D),
     ["etf_book_vs_cash.generated", "etf_book_vs_cash.cutoff"]),
    # r2664 bm-c: ② now prints the clock bar the cap was minted on and the heat axis that
    # sits behind it, by date. Both are fields the cap face carries through `read_published`
    # (clock_axis.bar / .heat_asof), so the sentence is read against the face that issued it
    # instead of sitting unpaid (r2475: a dated sentence with no rule is a mapping debt).
    (re.compile(r"这顶帽子按 " + _D + r" 的时钟铸出，但 heat@" + _D + r" 落后一天"),
     ["cap_vs_book.clock_axis.bar", "cap_vs_book.clock_axis.heat_asof"]),
    # r2669 bm-c: ⑥'s "which book is this page" line (r1580) names both books' decision
    # bars and then the ticket's own file name -- three printed days, none claimed, so the
    # leg could only say "this sentence cannot be dated" while the page JSON already carries
    # both days (`book_identity.ledger.bar` / `book_identity.ticket.bar`). Mapping debt,
    # not a content defect (r2475 family): the rule claims the file-name date too, so the
    # whole line is read as one paper instead of one claim plus one orphan.
    (re.compile(r"决策 bar " + _D + r"（`results/etf_book_forward/LEDGER\.json`）｜执行单 = .*? · 决策 bar "
                + _D + r"（`results/etf_book_order/TICKET-" + _D + r"\.json`）"),
     ["book_identity.ledger.bar", "book_identity.ticket.bar", "book_identity.ticket.bar"]),
    # r2733 bm-c: ⑥'s new execution note quotes the fill-window face, which priced the
    # same ticket one-shot vs 3/5/8/20 days.  The sentence names the panel it was measured
    # on; that day is `etf_fill_window.evidence_cutoff` on this page's own JSON, so the
    # line is checkable rather than exempt (r2475: name the field that issued the date).
    (re.compile(r"\*\*要真把一笔大钱装进去，怎么下单\*\*（盘口 " + _D),
     ["etf_fill_window.evidence_cutoff"]),
    (re.compile(r"`results/etf_book_fill_window_beta\.json`（盘口 " + _D + r"）"),
     ["etf_fill_window.evidence_cutoff"]),
    # r2762 bm-c: ⑥b's two dated sentences (the "截至" clause and the provenance line).
    # Both days are fields the year face carries on this page's own JSON, so the lines
    # are checkable rather than exempt (r2475: name the field that issued the date).
    (re.compile(r"2026 年还没走完（截至 " + _D + r"）"),
     ["etf_2026.evidence_cutoff"]),
    (re.compile(r"出处：`results/etf_book_2026_recurrence\.json`（generated " + _D
                + r".*?cutoff " + _D),
     ["etf_2026.generated", "etf_2026.evidence_cutoff"]),
    # r2784 bm-c: the premium gate's provenance line prints two days -- the session it
    # priced and the day its prices were fetched -- and no rule read the fetch day, so
    # every morning after a 01:xx run the page carried one unmapped date (the file-name
    # day is already sorted as `identifier`). Both days ride on this page's own JSON
    # under `etf_premium_gate` (`session` / `fetched_at`), so the line is checkable
    # rather than exempt (r2475: name the field that issued the date).
    (re.compile(r"出处：`results/etf_premium/PREMIUM-20\d{2}-\d{2}-\d{2}\.json`（场 " + _D
                + r"·取价 " + _D + r"[^·]*·闸阈值是冻结常量）"),
     ["etf_premium_gate.session", "etf_premium_gate.fetched_at"]),
]

# A date that rides inside a file name (`TICKET-2026-11-17.json`) names a paper; it does not
# claim that a field carries that day. Sorted into its own bucket and printed, never counted
# as checked (r1674's contract for `_date_claims.unmapped_classifier`).
_FILE_DATE = re.compile(r"[\w\-.\\/]*-20\d{2}-\d{2}-\d{2}(?:T[\d:+\-]+)?\.[A-Za-z0-9]{2,5}")


def _unmapped_classifier(rec):
    line = rec.get("line") or ""
    date = rec.get("date") or ""
    if not date:
        return None
    for m in _FILE_DATE.finditer(line):
        if date in m.group(0):
            return "identifier"
    # r2122: the lane rows list the sessions they owe ("欠 N 个会话：<day>、<day>…").  Those
    # days are the official calendar's sessions between that lane's own tail and the page's
    # reference day -- not a field any lane publishes -- so they are counted and printed
    # beside the checked dates instead of being passed as checked.
    if "属主" in line and re.search(r"欠 \d+ 个会话：", line):
        return "owed_sessions"
    # r2122: three more families print dates this page does not originate, so they are
    # counted under the reason that keeps them unchecked -- quoting a producer's own
    # sentence is not the same as this page being able to verify the day (r1471).
    if "未定稿 bar：" in line:
        return "provisional_bars"
    if "哪张回执说话" in line:
        return "receipt_ledger"
    if "读数陈旧" in line or "帽子的价目表" in line:
        return "quoted_producer_sentence"
    # r2346: the answer book quotes each card's own capacity / open-capital sentence verbatim,
    # build stamp included.  This page carries that sentence, not the stamp's field, so the
    # dates inside it are a producer's own words (r1471) -- counted and printed beside the
    # checked dates, never passed as checked.
    if "自己采纳的" in line or re.search(r"（results/bench_[a-z0-9_]+\.json @", line):
        return "quoted_producer_sentence"
    return None

# Dates that are rule constants, not data claims: 月界（2026-10-01）is when a gate opens, and
# no field can disagree with it. They are counted and printed separately -- a policy date that
# quietly joined the pass bucket would be the "unmapped becomes green" defect (r1671).
POLICY_RULES = [
    re.compile(r"月界（" + _D + "）"),
]

# Only sentences that assert a number about the reader's own day. `honest` marks the forms
# that say the day has nothing yet -- those are the cure, not the disease.
DAY_CLAIM_RULES = [
    (re.compile(r"今日 [+\-−]?¥[\d,]+"), "rollup.day_pnl_cny", "asserts today's P&L"),
    (re.compile(r"今日 \*\*未判\*\*"), "risk_tape.kill_day_unavailable", "asserts today's read"),
    (re.compile(r"杀跌日，今日 (是|否)"), "risk_tape.kill_day", "asserts today's session"),
    # r1299: the basis-timing sentence read 「今天」 over the carry face's own bar, and that bar
    # sits one session behind the page whenever the basis panel lags (11-16 against a 11-17
    # page). Both halves -- in band and not in band -- are one claim about one field.
    (re.compile(r"(今天|在 \d{4}-\d{2}-\d{2} 那根 bar 上)\*\*四个品种都不在带内\*\*"),
     "carry_timing.evidence_cutoff", "asserts the timing state on the carry face's own bar"),
    (re.compile(r"(今天|在 \d{4}-\d{2}-\d{2} 那根 bar 上)在带内：\*\*"),
     "carry_timing.evidence_cutoff", "asserts the timing state on the carry face's own bar"),
]
DAY_HONEST_RULES = [
    re.compile(r"今日尚未有 ?bar"),
    re.compile(r"今日 09:15 起随源点亮"),
    # r2669 bm-c: ⑥ prints an explicit "no day today" when the books behind the section
    # cannot agree on one day (「换成日历日期：今天不印」). It promises no number and names
    # the reason, so there is no day for a reader to mis-date -- the same family as
    # 「今日尚未有 bar」; it was counted as debt only because no rule matched (r2346).
    re.compile(r"换成日历日期：\*\*今天不印\*\*"),
    # r2346: "I am not printing a number today" is the cure in the same family as
    # "今日尚未有 bar" -- the sentence promises no number, so there is nothing for a reader
    # to mis-date.  Three lines on the 2026-12-01 page (empty premium face, missing gate
    # face, premium leg that cannot be priced) were counted as debt only because no rule
    # existed, so the reader was shown "11 lines nobody can date" instead of "3 faces that
    # honestly have nothing to print".  The lookaheads keep the escape narrow: a line that
    # carries a yen figure or a percentage BEFORE the words cannot borrow it (a number plus
    # "今天不印数" is a contradiction, not an honest form) -- see selftest L3b.
    # r2346: the honest "no number today" form.  The guard is semantic, not punctuation:
    # a line may print a threshold ("多付到 ¥500 就提示停手") — the old ¥ lookahead threw that
    # honest sentence into the debt bucket — but it must also name a face that has nothing to
    # give (未产出 / 读不到 / 零行 / 缺面 / 不冒充).  A line that just prints a reading and then
    # says "今天不印数" is a contradiction and stays debt (selftest L16c).
    re.compile(r"^(?!.*\d\.\d+%).*(?:未产出|读不到|零行|缺面|不冒充).*—+今天不印数\s*$"),
    # r2766 bm-c: the fill-window note's "other tape" form prints no number and names why
    # (「量的是另一个盘口，与这一页票面不是同一天」), so it belongs to the same honest
    # no-number family as 「今天不印数」 -- the line was counted as debt only because the
    # producer changed shape and no rule matched the new sentence.
    re.compile(r"成交窗口面量的是另一个盘口，与这一页票面不是同一天——今天不印这个数\s*$"),
    # r1299: a quoted description of what a number IS (「这段现金按今天的利率值多少」 in a
    # sentence that says it is not folded into NAV) states the reading's nature, not a number
    # about a day. Anchored on the quote itself, so the same words outside 「」 stay unanchored.
    re.compile(r"「这段现金按今天的利率值多少」"),
]

CLEAN = ("PRINTED_DATES_AGREE",)


def _printed_rows(text):
    """Every printed line under its heading -- the date audit reads all of them.

    `live_book_day_words._printed_census` keeps only today-word lines because there the two
    questions sit on the same sentences. Here they do not: the one-pager prints 23 dates and
    only 5 of them are near a today-word, so reusing that row filter would audit 5 of 23 and
    call the rest unmapped -- a face that measures the wrong paper (E240 family).
    """
    rows, heading = [], "(页首)"
    for line in (text or "").split("\n"):
        if line.startswith("## "):
            heading = line[3:].strip()[:46]
        if not line.strip():
            continue
        rows.append({"heading": heading, "line": line.strip()[:400],
                     "self_dated": bool(LBW.DATE_IN_TEXT.search(line))})
    return rows


def _day_word_rows(rows):
    return [r for r in rows if any(w in (r.get("line") or "") for w in LBW.DAY_WORDS)]


def _day_claims(rows, page_day, bar_day, rules=None, bar_for=None, honest_forms=None):
    """Value-claiming today-words, each read against the day the page's own bar falls on.

    `bar_for(field) -> day` lets a paper whose sections are priced on different bars answer
    per sentence instead of borrowing one page-wide bar (r1674: the daily report puts today's
    floor-compliance count beside the ETF book's Friday price). `honest_forms` replaces the
    page's own list of forms that say the day has nothing yet.
    """
    rules = DAY_CLAIM_RULES if rules is None else rules
    honest_pats = DAY_HONEST_RULES if honest_forms is None else honest_forms
    claims, offenders, honest = [], [], []
    for row in rows or []:
        line = row.get("line") or ""
        if any(p.search(line) for p in honest_pats):
            honest.append({"heading": row.get("heading"), "line": line[:140]})
            continue
        for pat, field, why in rules:
            if not pat.search(line):
                continue
            bar = bar_for(field) if bar_for is not None else bar_day
            stale = bool(page_day and bar and page_day != bar)
            rec = {"heading": row.get("heading"), "field": field, "why": why,
                   "page_day": page_day, "bar_day": str(bar)[:10] if bar else None,
                   "reading": "stale_day" if stale else "same_day",
                   "line": line[:160]}
            claims.append(rec)
            if stale:
                offenders.append(rec)
            break
    return {"n_claims": len(claims), "n_stale": len(offenders),
            "n_honest_forms": len(honest), "claims": claims[:20],
            "offenders": offenders[:20], "honest": honest[:10]}


def census(doc, printed):
    """Two papers, two questions: the printed dates, and the day words that assert a number."""
    ret = {"artifact": None, "page_day": None, "bar_day": None, "verdict": "UNREADABLE",
           "sentence": "", "printed": {"state": "not_measured"},
           "date_claims": {"state": "not_measured"}, "day_claims": {"state": "not_measured"}}
    if not isinstance(doc, dict) or not doc:
        ret["sentence"] = "一页纸的 JSON 读不出来——这不是「没有日词」，是没法核验。"
        return ret
    ret["page_day"] = str(doc.get("day") or "")[:10] or None
    ret["bar_day"] = str((doc.get("freshness") or {}).get("expected_bar") or "")[:10] or None
    if printed is None:
        ret["printed"] = {"state": "unreadable"}
        ret["verdict"] = "UNVERIFIED_PRINTED_FACE"
        ret["sentence"] = ("一页纸的印刷面读不出来（只读到 JSON）——「没核到」不等于「没问题」，"
                           "所以这一面不给绿。")
        return ret
    rows = _printed_rows(printed)
    day_rows = _day_word_rows(rows)
    honest_rows = [r for r in day_rows
                   if any(p.search(r.get("line") or "") for p in DAY_HONEST_RULES)]
    debt_rows = [r for r in day_rows if r not in honest_rows]
    heads = []
    for r in rows:
        if r["heading"] not in heads:
            heads.append(r["heading"])
    undated = [r for r in debt_rows if not r["self_dated"]]
    pr = {"state": "ok", "n_lines": len(day_rows), "n_all_lines": len(rows),
          "n_headings": len(heads), "n_honest": len(honest_rows),
          "n_self_dated": len(debt_rows) - len(undated),
          "n_undated": len(undated), "undated": undated[:40],
          "headings": heads[:12], "rows": rows}
    ret["printed"] = pr
    ret["date_claims"] = LBW._date_claims(rows, doc, rules=CLAIM_RULES,
                                          unmapped_classifier=_unmapped_classifier)
    policy = []
    if ret["date_claims"].get("unmapped"):
        keep = []
        for r in ret["date_claims"]["unmapped"]:
            if any(p.search(r.get("line") or "") for p in POLICY_RULES):
                policy.append(r)
            else:
                keep.append(r)
        ret["date_claims"]["unmapped"] = keep
        ret["date_claims"]["n_unmapped"] = len(keep)
    ret["date_claims"]["n_policy"] = len(policy)
    ret["date_claims"]["policy"] = policy
    ret["day_claims"] = _day_claims(day_rows, ret["page_day"], ret["bar_day"])
    dc, dy = ret["date_claims"], ret["day_claims"]
    if dc.get("n_mismatch"):
        ret["verdict"] = "PRINTED_DATE_MISMATCH"
    elif dy.get("n_stale"):
        ret["verdict"] = "DAY_WORD_ON_STALE_PAGE"
    elif pr.get("n_undated"):
        # a today-word that names no day at all is the reader-facing debt, and it comes
        # before any date-rule gap: "有人读不出这一天" outranks "这一处我还没规则可核".
        ret["verdict"] = "PRINTED_BUT_UNANCHORED"
    elif (dc.get("n_claims") and not dc.get("n_unmapped") and not dc.get("n_unverifiable")
          and dc.get("n_ok") == dc.get("n_claims")):
        ret["verdict"] = "PRINTED_DATES_AGREE"
    else:
        ret["verdict"] = "PRINTED_SELF_DATED"
    ret["sentence"] = sentence(ret)
    return ret


def sentence(c):
    pr, dc, dy = c.get("printed") or {}, c.get("date_claims") or {}, c.get("day_claims") or {}
    if c["verdict"] == "PRINTED_DATE_MISMATCH":
        named = "；".join("「%s」里写 `%s`，而 %s 是 `%s`"
                         % (r["heading"], r["date"], r["field"], r["expected"])
                         for r in (dc.get("mismatches") or [])[:4])
        return ("**一页纸上 %d 处日期里，有 %d 处与它引用的那张面对不上**：%s。"
                % (dc.get("n_claims", 0), dc.get("n_mismatch", 0), named))
    if c["verdict"] == "DAY_WORD_ON_STALE_PAGE":
        named = "；".join("「%s」" % r["line"][:60] for r in (dy.get("offenders") or [])[:4])
        return ("**本页是 %s 的页面，可它拿「今天/今日」说的是 %s 那根 bar 的数**（%d 处）：%s。"
                "读者在 %s 打开这页，读到的是自己今天的数，而那张面停在 %s。"
                % (c.get("page_day") or "?", c.get("bar_day") or "?", dy.get("n_stale", 0),
                   named, c.get("page_day") or "?", c.get("bar_day") or "?"))
    if c["verdict"] == "PRINTED_DATES_AGREE":
        return ("**一页纸上 %d 处日期逐句对上了它引用的那张面**（%d 条规则，0 处判不了，"
                "0 处无规则可核）；日词 %d 行全部自带日期，其中 %d 处拿「今天」说数的地方"
                "落在本页自己的 bar（%s）上。这一面核的是「句子写的日子 == 那个字段写的日子」，"
                "不核那个字段本身对不对。"
                % (dc.get("n_claims", 0), dc.get("n_rules", 0), pr.get("n_lines", 0),
                   dy.get("n_claims", 0), c.get("bar_day") or "?"))
    if c["verdict"] == "PRINTED_SELF_DATED":
        return ("**一页纸上 %d 行日词都自带日期，但 %d 处日期没有规则可核 / %d 处字段缺失**——"
                "核不了的不算对上，这一面不给绿。"
                % (pr.get("n_lines", 0), dc.get("n_unmapped", 0), dc.get("n_unverifiable", 0)))
    if c["verdict"] == "PRINTED_BUT_UNANCHORED":
        # r2346: the verdict used to say only how many lines it could not read.  A count with
        # no names is the r2226 defect -- the reader cannot tell which sentences to fix, and
        # the next round re-derives the same number.  Name them, heading first.
        named = "；".join("「%s」%s" % (r.get("heading") or "?",
                                       (r.get("line") or "")[:46])
                         for r in (pr.get("undated") or [])[:5])
        return ("**一页纸上 %d 行日词、%d 行读不出是哪一天**——规则还没覆盖这些句子，"
                "所以这一面说不出它们对不对。读不出的是：%s%s。"
                % (pr.get("n_lines", 0), pr.get("n_undated", 0), named,
                   "（还有 %d 行没列出）" % (pr.get("n_undated", 0) - 5)
                   if pr.get("n_undated", 0) > 5 else ""))
    return c["sentence"] or "**这一面没有结论**。"


def _read(json_face=JSON_FACE, page_face=PAGE_FACE):
    """(doc, printed, error). The page is read through the published pair, never a guess."""
    try:
        with open(json_face, "r", encoding="utf-8") as fh:
            doc = json.load(fh) or {}
    except (OSError, ValueError) as exc:
        return None, None, "%s: %s" % (type(exc).__name__, exc)
    printed = None
    try:
        with open(page_face, "r", encoding="utf-8") as fh:
            printed = fh.read()
    except (OSError, ValueError):
        printed = None
    return doc, printed, None


def run(out=FACE):
    doc, printed, err = _read()
    if err:
        print("LIVE_USAGE_DAY_WORDS_UNREADABLE %s" % err)
        return 2
    c = census(doc, printed)
    c["script"] = "live_usage_day_words"
    c["artifact"] = "docs/live_usage/LIVE-latest.json"
    c["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(c, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("%s | %s" % (c["verdict"], c["sentence"]))
    return 0 if c["verdict"] in CLEAN else 1


def check():
    doc, printed, err = _read()
    if err:
        print("CHECK_UNREADABLE %s" % err)
        return 2
    c = census(doc, printed)
    pr, dc, dy = c["printed"], c["date_claims"], c["day_claims"]
    print("verdict %s | page %s | bar %s | printed %s lines (self-dated %s / undated %s)"
          % (c["verdict"], c.get("page_day") or "?", c.get("bar_day") or "?",
             pr.get("n_lines", "-"), pr.get("n_self_dated", "-"), pr.get("n_undated", "-")))
    print("  DATES claims %s | ok %s | mismatch %s | unverifiable %s | unmapped %s | rules %s"
          % (dc.get("n_claims", "-"), dc.get("n_ok", "-"), dc.get("n_mismatch", "-"),
             dc.get("n_unverifiable", "-"), dc.get("n_unmapped", "-"), dc.get("n_rules", "-")))
    print("  DAYS  claims %s | stale %s | honest-forms %s"
          % (dy.get("n_claims", "-"), dy.get("n_stale", "-"), dy.get("n_honest_forms", "-")))
    for r in dc.get("mismatches") or []:
        print("  DATE-MISMATCH %s | printed %s | %s = %s"
              % (r["heading"], r["date"], r["field"], r["expected"]))
    for r in dc.get("unmapped") or []:
        print("  DATE-UNMAPPED %s | %s | %s" % (r["heading"], r["date"], r["line"][:80]))
    if dc.get("buckets"):
        # a bucket is a reason a date is not checked; it is printed so the reader can see
        # what was set aside, and it never joins the ok count (r1674 contract).
        print("  DATE-BUCKETS %s" % ", ".join("%s=%s" % (k, v)
                                              for k, v in sorted(dc["buckets"].items())))
    for r in dy.get("offenders") or []:
        print("  STALE-DAY %s | page %s vs bar %s | %s"
              % (r["heading"], r["page_day"], r["bar_day"], r["line"][:100]))
    for r in dy.get("honest") or []:
        print("  HONEST-DAY %s | %s" % (r["heading"], r["line"][:90]))
    print(c["sentence"])
    return 0 if c["verdict"] in CLEAN else 1


def selftest():
    total = ok = 0

    def leg(name, cond, detail=""):
        nonlocal total, ok
        total += 1
        if cond:
            ok += 1
        else:
            print("FAIL %s %s" % (name, detail))

    def doc(day="2026-11-14", bar="2026-11-13", prior="2026-11-13"):
        return {"day": day, "generated": day + "T10:56:48",
                "freshness": {"expected_bar": bar, "book_panel_last_bar": bar},
                "market": {"asof": bar, "clock_asof": bar},
                "risk_tape": {"cutoff": bar},
                "etf_book": {"last_bar": bar, "first_bar": "2026-10-23"},
                "rollup": {"day_prior": prior},
                "national_team": {"s2_evidence_cutoff": "2026-08-31",
                                  "s3_evidence_cutoff": "2026-09-24"}}

    def page(day="2026-11-14", bar="2026-11-13", prior="2026-11-13", amount="0"):
        return "\n".join([
            "# CEO 实盘使用一页纸 · " + day,
            "> 自动生成 " + day + "T10:56:48",
            "## ⓪ 本页新鲜度",
            "- 最后必须已有 bar 的会话是 **" + bar + "**",
            "  - ⑥ ETF 复合书：截至 **" + bar + "**",
            "  - ③ 风险带（zt 四面板）：截至 **" + bar + "**",
            "  - ① 市场政体态：截至 **" + bar + "**",
            "- 书的定价面板尾 bar：**" + bar + "**",
            "## ① 市场判定",
            "- **当前政体态：RED**（shadow 探测）· asof " + bar,
            "- **市场时钟**：`RED_COOL`（asof " + bar + "）",
            "- **市场风险面**：截止 " + bar + " · 涨停池 37 · 读法：跌停≥涨停 → 杀跌日，今日 否",
            "## ③ 六员分配",
            "- **六员合计**：今日 +¥" + amount + "（对比 " + prior + "）",
            "### 盘中档",
            "- 今日尚未有 bar（上一场收盘档·09:15 起随源点亮）",
            "  - 510050：上一场收盘 2.889（上一场收盘档（今日 09:15 起随源点亮））",
            "## ⑥ ETF 复合书",
            "- **账本**：2026-10-23 播种 → " + bar,
        ])

    # L1 a Saturday page whose P&L is priced on Friday is named with both days
    c = census(doc(), page())
    leg("L1 stale day word is an offender", c["verdict"] == "DAY_WORD_ON_STALE_PAGE", c["verdict"])
    leg("L1b sentence names both days",
        "2026-11-14" in c["sentence"] and "2026-11-13" in c["sentence"], c["sentence"][:80])
    leg("L1c the kill-day sentence is named too", c["day_claims"]["n_stale"] >= 1)

    # L2 the same page on a session day is green
    c2 = census(doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12"),
                page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234"))
    leg("L2 same day is green", c2["verdict"] == "PRINTED_DATES_AGREE",
        "%s claims=%s ok=%s unmapped=%s unverif=%s undated=%s fields=%s"
        % (c2["verdict"], c2["date_claims"].get("n_claims"), c2["date_claims"].get("n_ok"),
           c2["date_claims"].get("n_unmapped"), c2["date_claims"].get("n_unverifiable"),
           c2["printed"].get("n_undated"),
           [r["field"] for r in c2["date_claims"].get("claims") or []
            if r.get("reading") == "unverifiable"]))

    # L3 the honest forms are never offenders
    c3 = census(doc(), page())
    leg("L3 honest no-bar form counted apart", c3["day_claims"]["n_honest_forms"] >= 2,
        str(c3["day_claims"]["n_honest_forms"]))

    # L4 a printed date that disagrees with its field is a mismatch (both dates printed)
    bad = page().replace("定价面板尾 bar：**2026-11-13**", "定价面板尾 bar：**2026-11-12**")
    c4 = census(doc(), bad)
    leg("L4 date mismatch", c4["verdict"] == "PRINTED_DATE_MISMATCH", c4["verdict"])
    leg("L4b both dates printed", "2026-11-12" in c4["sentence"] and "2026-11-13" in c4["sentence"])

    # L5 an unreadable paper is never clean
    c5 = census(doc(), None)
    leg("L5 unreadable paper", c5["verdict"] == "UNVERIFIED_PRINTED_FACE", c5["verdict"])
    leg("L5b not in CLEAN", c5["verdict"] not in CLEAN)

    # L6 a date no rule claims blocks the green rather than counting as checked
    same = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234")
    c6 = census(doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12"),
                same.replace("## ③ 六员分配", "## ③ 六员分配\n- 上个季度 2026-06-30 的读数"))
    leg("L6 unmapped date blocks green", c6["verdict"] == "PRINTED_SELF_DATED", c6["verdict"])
    leg("L6b unmapped counted", c6["date_claims"]["n_unmapped"] >= 1)

    # L7 the JSON missing is unreadable, not zero day words
    c7 = census({}, page())
    leg("L7 missing doc", c7["verdict"] == "UNREADABLE", c7["verdict"])

    # L7c a rule constant (月界) is counted apart and never counts as checked
    c7c = census(doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12"),
                 same + "\n- 公司自动实盘开闸=月界（2026-10-01）+CEO 唯一门")
    leg("L7c policy date keeps the page green", c7c["verdict"] == "PRINTED_DATES_AGREE",
        c7c["verdict"])
    leg("L7d policy date is counted, not checked",
        c7c["date_claims"].get("n_policy") == 1
        and c7c["date_claims"].get("n_claims") == c2["date_claims"].get("n_claims"),
        "policy=%s claims=%s vs base=%s" % (c7c["date_claims"].get("n_policy"),
                                            c7c["date_claims"].get("n_claims"),
                                            c2["date_claims"].get("n_claims")))

    # L8 the real published pair (whatever it says today) must be self-consistent to parse
    try:
        rdoc, rprinted, rerr = _read()
    except Exception as exc:  # pragma: no cover
        rdoc, rprinted, rerr = None, None, str(exc)
    leg("L8 live pair readable", rerr is None and isinstance(rdoc, dict), str(rerr))
    if rerr is None and rprinted is not None:
        live = census(rdoc, rprinted)
        leg("L8b live pair yields a verdict", live["verdict"] in (
            "PRINTED_DATES_AGREE", "PRINTED_DATE_MISMATCH", "DAY_WORD_ON_STALE_PAGE",
            "PRINTED_SELF_DATED", "PRINTED_BUT_UNANCHORED"), live["verdict"])

    # L9 (r1310) the ticket-provenance sentences r1779/r1787 put on the page name fields
    # that exist; a file-name date in the same line is an identifier, not a claim. Both
    # halves are pinned, because the failure mode this round fixed was 19 dates with no rule
    # at all, and the failure mode of the fix would be a rule that matches the shape but
    # never reads the field (a rule-shaped pass, r1471 family).
    d9 = doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12")
    d9["etf_order"] = {"decision_bar": "2026-11-13", "bar": "2026-11-13",
                       "generated": "2026-11-13T10:00:00+08:00"}
    p9 = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234") + "\n" + "\n".join([
        "- **照做版执行单**（决策 bar 2026-11-13·成交在下一交易日开盘）",
        "- 出处：`results/etf_book_order/TICKET-2026-11-13.json`"
        "（generated 2026-11-13T10:00:00·cutoff 2026-11-13）",
    ])
    c9 = census(d9, p9)
    dc9 = c9["date_claims"]
    leg("L9 ticket provenance dates are read, not left unmapped",
        dc9.get("n_unmapped") == 0 and dc9.get("n_mismatch") == 0
        and any(r.get("field") == "etf_order.decision_bar"
                for r in dc9.get("claims") or []),
        "unmapped=%s mismatch=%s fields=%s"
        % (dc9.get("n_unmapped"), dc9.get("n_mismatch"),
           sorted({r.get("field") for r in dc9.get("claims") or []})))
    leg("L9b the file-name date is bucketed as an identifier, never counted as checked",
        (dc9.get("buckets") or {}).get("identifier", 0) >= 1, dc9.get("buckets"))

    d10 = dict(d9)
    d10["etf_order"] = dict(d9["etf_order"], bar="2026-11-12")
    c10 = census(d10, p9)
    leg("L10 a provenance date the field does not carry is a mismatch",
        c10["verdict"] == "PRINTED_DATE_MISMATCH", c10["verdict"])

    # L10b/L10c (r2717) the ticket-bar sentences. On 2026-12-10 the page printed its own ticket
    # bar next to a declaration bar that by design lags one session, and the audit called four
    # correct lines liars. Pin both halves: with bar != declaration_bar the sentence stays
    # green and the RIGHT-HAND date is read against etf_order.bar; move etf_order.bar off the
    # printed date and the same sentence must go red (a rule that matches the shape but reads
    # no field would pass both, r1471 family).
    d10b = doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12")
    d10b["etf_order"] = {"bar": "2026-11-13", "decision_bar": "2026-11-13",
                         "generated": "2026-11-13T10:00:00+08:00",
                         "delta": {"current_bar": "2026-11-12",
                                   "mark_account_bar": "2026-11-12",
                                   "declaration_bar": "2026-11-12"}}
    p10b = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234") + "\n" + "\n".join([
        "- **今天要做的动作**（同一张票面里的换仓差量·账面持仓 bar 2026-11-12"
        " → 票面 bar 2026-11-13）：换仓：一部分卖出、一部分买入",
        "- 也和这一句一起读：票面自标「目标动过、但没有成交记录解释这次移动」"
        "（2026-11-12 → 2026-11-13，账面零成交）——所以这一段是把账面拉到今天这张单。",
    ])
    c10b = census(d10b, p10b)
    dc10b = c10b["date_claims"]
    leg("L10b a lagging declaration bar does not make a correct ticket line red",
        dc10b.get("n_mismatch") == 0 and dc10b.get("n_unmapped") == 0,
        "mismatch=%s unmapped=%s" % (dc10b.get("n_mismatch"), dc10b.get("n_unmapped")))
    leg("L10c the right-hand date of a ticket line is read against etf_order.bar",
        any(r.get("field") == "etf_order.bar" and r.get("date") == "2026-11-13"
            for r in dc10b.get("claims") or [])
        and not any(r.get("field") == "etf_order.delta.declaration_bar"
                    for r in dc10b.get("claims") or []),
        sorted({(r.get("field"), r.get("date")) for r in dc10b.get("claims") or []}))
    d10c = dict(d10b)
    d10c["etf_order"] = dict(d10b["etf_order"], bar="2026-11-12")
    c10c = census(d10c, p10b)
    leg("L10d moving the ticket bar off the printed date turns the line red",
        c10c["verdict"] == "PRINTED_DATE_MISMATCH", c10c["verdict"])

    # L11 (r1849) section 6's premium sentence: the producer now stamps the premium face's own
    # session, so the line is self-dated and the date is read against that field. All three
    # shapes are pinned -- stamped and read, stamped but the field carries another day, and the
    # old bare today-word -- because the failure this round removed was a line nobody could
    # read, and the failure a lazy fix would add is a rule that matches the shape but never
    # reads the field (r1471 family).
    d11 = doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12")
    d11["etf_premium"] = {"ticket_session": "2026-11-13"}
    _prem = ("- 白话：¥4,342 约等于这本书 12.29% 年化产出的 **0.1 年**。"
             "溢价不是手续费；而且")
    p11 = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234") + "\n" + (
        _prem + "在 2026-11-13 这一档，159655 正站在它自己一年里最贵的那一头")
    c11 = census(d11, p11)
    dc11 = c11["date_claims"]
    leg("L11 the stamped premium sentence is self-dated and read, not left unmapped",
        dc11.get("n_unmapped") == 0 and dc11.get("n_mismatch") == 0
        and any(r.get("field") == "etf_premium.ticket_session"
                for r in dc11.get("claims") or []),
        "unmapped=%s fields=%s" % (dc11.get("n_unmapped"),
                                   sorted({r.get("field") for r in dc11.get("claims") or []})))
    d11b = dict(d11)
    d11b["etf_premium"] = {"ticket_session": "2026-11-12"}
    c11b = census(d11b, p11)
    leg("L11b a premium date the face does not carry is a mismatch",
        c11b["verdict"] == "PRINTED_DATE_MISMATCH", c11b["verdict"])
    c11c = census(d11, page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12",
                            amount="1,234") + "\n" + _prem
                  + "今天 159655 正站在它自己一年里最贵的那一头")
    leg("L11c a bare today-word on the premium line is reported, not passed",
        c11c["verdict"] == "PRINTED_BUT_UNANCHORED",
        "%s undated=%s" % (c11c["verdict"], c11c["printed"].get("n_undated")))

    # L12 (r1849) the provenance lines the carry section prints. With the last bare today-word
    # gone this face exposed 20 dates no rule claimed; each now maps to a field the page already
    # carries. Pinned both ways: the line is read (not unmapped) AND a date the face does not
    # carry is a mismatch -- a rule that matches the shape but reads nothing would pass the
    # first half alone (r1471 family).
    d12 = doc(day="2026-11-18", bar="2026-11-18", prior="2026-11-17")
    d12["carry_margin"] = {"source_generated": "2026-11-18T16:10:55+0800",
                           "evidence_cutoff": "2026-11-18"}
    d12["carry_roll_cost"] = {"source_generated": "2026-11-18T16:08:50",
                              "evidence_cutoff": "2026-11-18"}
    d12["carry_marks"] = {"source_generated": "2026-11-18T16:56:04",
                          "evidence_cutoff": "2026-11-17"}
    p12 = page(day="2026-11-18", bar="2026-11-18", prior="2026-11-17", amount="1,234") + "\n" + "\n".join([
        "- 出处：`results/idx_fut_carry_margin.json`｜generated 2026-11-18T16:10:55+0800"
        "｜cutoff 2026-11-18｜保证金率=规则参数扫描（非本书测度）",
        "- 出处：`results/idx_fut_carry_risk.json`｜generated 2026-11-18T16:08:50｜cutoff 2026-11-18",
        "- 出处：`results/futures_book_marks.json`｜generated 2026-11-18T16:56:04｜cutoff 2026-11-17",
    ])
    c12 = census(d12, p12)
    dc12 = c12["date_claims"]
    _f12 = sorted({r.get("field") for r in dc12.get("claims") or []})
    leg("L12 the carry provenance dates are read, not left unmapped",
        dc12.get("n_unmapped") == 0 and dc12.get("n_mismatch") == 0
        and "carry_margin.source_generated" in _f12
        and "carry_margin.evidence_cutoff" in _f12
        and "carry_marks.evidence_cutoff" in _f12,
        "unmapped=%s mismatch=%s fields=%s"
        % (dc12.get("n_unmapped"), dc12.get("n_mismatch"), _f12))
    d12b = dict(d12)
    d12b["carry_margin"] = {"source_generated": "2026-11-18T16:10:55+0800",
                            "evidence_cutoff": "2026-11-17"}
    c12b = census(d12b, p12)
    leg("L12b a carry cutoff the face does not carry is a mismatch",
        c12b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "carry_margin.evidence_cutoff"
                for r in c12b["date_claims"].get("mismatches") or []),
        "%s mismatches=%s" % (c12b["verdict"],
                              [(r.get("field"), r.get("date"), r.get("expected"))
                               for r in c12b["date_claims"].get("mismatches") or []]))

    # L13 (r1912) section 6's provenance line -- the one the chain leg caught the morning
    # after it was added. Pinned both ways like L12: the two dates are read, and a cutoff the
    # face does not carry is a mismatch rather than a silent pass.
    d13 = doc(day="2026-11-21", bar="2026-11-20", prior="2026-11-19")
    d13["idle_cash"] = {"source_generated": "2026-11-21T12:00:46",
                        "evidence_cutoff": "2026-11-20"}
    p13 = page(day="2026-11-21", bar="2026-11-20", prior="2026-11-19", amount="1,234") + "\n" + \
        "- 出处：`results/etf_book_idle_cash.json`｜generated 2026-11-21T12:00:46｜cutoff 2026-11-20"
    c13 = census(d13, p13)
    dc13 = c13["date_claims"]
    _f13 = sorted({r.get("field") for r in dc13.get("claims") or []})
    leg("L13 the idle-cash provenance dates are read, not left unmapped",
        dc13.get("n_unmapped") == 0 and dc13.get("n_mismatch") == 0
        and "idle_cash.source_generated" in _f13
        and "idle_cash.evidence_cutoff" in _f13,
        "unmapped=%s mismatch=%s fields=%s"
        % (dc13.get("n_unmapped"), dc13.get("n_mismatch"), _f13))
    d13b = dict(d13)
    d13b["idle_cash"] = {"source_generated": "2026-11-21T12:00:46",
                         "evidence_cutoff": "2026-11-19"}
    c13b = census(d13b, p13)
    leg("L13b an idle-cash cutoff the face does not carry is a mismatch",
        c13b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "idle_cash.evidence_cutoff"
                for r in c13b["date_claims"].get("mismatches") or []),
        "%s mismatches=%s" % (c13b["verdict"],
                              [(r.get("field"), r.get("date"), r.get("expected"))
                               for r in c13b["date_claims"].get("mismatches") or []]))

    # L14 (r1939) the substitution provenance line gained its producer stamp, so it now carries
    # two dates. Pinned both ways: both are read, and a stamp the page does not hold is a
    # mismatch -- a rule that matched the shape and read nothing would pass the first half.
    d14 = doc(day="2026-11-22", bar="2026-11-20", prior="2026-11-19")
    d14["capital_substitution"] = {"source_generated": "2026-11-22T18:08:52+08:00",
                                   "evidence_cutoff": "2026-11-20"}
    p14 = page(day="2026-11-22", bar="2026-11-20", prior="2026-11-19", amount="1,234") + "\n" + \
        "- 出处：`results/capital_substitution.json`｜cutoff 2026-11-20" \
        "｜generated 2026-11-22T18:08:52+08:00"
    c14 = census(d14, p14)
    dc14 = c14["date_claims"]
    _f14 = sorted({r.get("field") for r in dc14.get("claims") or []})
    leg("L14 the substitution provenance dates are read, not left unmapped",
        dc14.get("n_unmapped") == 0 and dc14.get("n_mismatch") == 0
        and "capital_substitution.source_generated" in _f14
        and "capital_substitution.evidence_cutoff" in _f14,
        "unmapped=%s mismatch=%s fields=%s"
        % (dc14.get("n_unmapped"), dc14.get("n_mismatch"), _f14))
    d14b = dict(d14)
    d14b["capital_substitution"] = {"source_generated": "2026-11-22T18:08:52+08:00",
                                    "evidence_cutoff": "2026-11-19"}
    c14b = census(d14b, p14)
    leg("L14b a substitution cutoff the face does not carry is a mismatch",
        c14b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "capital_substitution.evidence_cutoff"
                for r in c14b["date_claims"].get("mismatches") or []),
        "%s mismatches=%s" % (c14b["verdict"],
                              [(r.get("field"), r.get("date"), r.get("expected"))
                               for r in c14b["date_claims"].get("mismatches") or []]))

    # L15 (r1950) the sign-prior block carries the same two-part provenance line. Pinned
    # both ways for the same reason as L14: a rule that matched the shape and read nothing
    # would pass the first half; a cutoff the face does not carry must be red.
    d15 = doc(day="2026-11-22", bar="2026-11-20", prior="2026-11-19")
    d15["sign_prior"] = {"source_generated": "2026-11-22T18:58:32+08:00",
                         "evidence_cutoff": "2026-11-20"}
    p15 = page(day="2026-11-22", bar="2026-11-20", prior="2026-11-19", amount="1,234") + "\n" + \
        "  - 出处：`results/etf_sign_prior.json`｜cutoff 2026-11-20" \
        "｜generated 2026-11-22T18:58:32+08:00"
    c15 = census(d15, p15)
    dc15 = c15["date_claims"]
    _f15 = sorted({r.get("field") for r in dc15.get("claims") or []})
    leg("L15 the sign-prior provenance dates are read, not left unmapped",
        dc15.get("n_unmapped") == 0 and dc15.get("n_mismatch") == 0
        and "sign_prior.source_generated" in _f15
        and "sign_prior.evidence_cutoff" in _f15,
        "unmapped=%s mismatch=%s fields=%s"
        % (dc15.get("n_unmapped"), dc15.get("n_mismatch"), _f15))
    d15b = dict(d15)
    d15b["sign_prior"] = {"source_generated": "2026-11-22T18:58:32+08:00",
                          "evidence_cutoff": "2026-11-19"}
    c15b = census(d15b, p15)
    leg("L15b a sign-prior cutoff the face does not carry is a mismatch",
        c15b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "sign_prior.evidence_cutoff"
                for r in c15b["date_claims"].get("mismatches") or []),
        "%s mismatches=%s" % (c15b["verdict"],
                              [(r.get("field"), r.get("date"), r.get("expected"))
                               for r in c15b["date_claims"].get("mismatches") or []]))

    # L16 (r2346) the honest "no number today" form and the twenty dates the 2026-12-01 page
    # printed with no rule to read them. Three legs, each pinning one failure mode this round
    # touched: (a) the honest form is counted apart from debt, (b) a line that contradicts
    # itself -- a percentage AND the words 今天不印数 -- is debt, not honest, (c) the unread
    # lines are NAMED in the sentence (r2226: a count with no names is the defect), and
    # (d) the new mapping rules read the field instead of merely matching the shape: a date
    # the face does not carry comes back as a mismatch.
    d16 = doc(day="2026-11-30", bar="2026-11-30", prior="2026-11-29")
    d16["risk_tape"]["panels"] = {"zt": {"cutoff": "2026-11-30"},
                                  "zbgc": {"cutoff": "2026-11-30"},
                                  "dtgc": {"cutoff": "2026-11-27"},
                                  "strong": {"cutoff": "2026-11-30"}}
    d16["risk_tape"]["kill_day_unavailable"] = {"zt_cutoff": "2026-11-30",
                                                "dtgc_cutoff": "2026-11-27"}
    d16["pair_rebalance"] = {"cutoff": "2026-11-30", "generated": "2026-12-01T00:45:29+08:00",
                             "bar_first": "2020-01-03", "bar_last": "2026-11-30"}
    d16["cb_sleeve_today"] = {"cutoff": "2026-11-30", "generated": "2026-12-01T00:47:49+08:00",
                              "window_first": "2020-02-29", "window_last_bar": "2026-11-30",
                              "decided_at": "2026-10-31", "applies_to": "2026-11-30",
                              "next_decision_day": "2026-11-30", "premium_asof": "2026-11-30"}
    d16["freshness"]["monthly"] = [{"face": "recommendation", "cutoff": "2026-11-02"}]
    _p16_extra = "\n".join([
        "- **两边的读数**：市场中位溢价 62.84%（自己的贵线 32.66%，贵）",
        "- **这一格的档位有多少是「挂着哪 20 只」**：袖读数离最近的档位线只有 **1.24pp**",
        "  - 配置参考名单（DIVLOWVOL·月度）：上次换仓 2026-11-02 · **在它的月度节律内**",
        "- **市场时钟**：`RED_HOT`（asof 2026-11-30）· 温度计 LHB 当日 101 行",
        "- **市场风险面**：截止 2026-11-30 · 涨停池 417 · 读法（机械口径）：bar 2026-11-30 "
        "**未判** —— 两池不在同一交易日（涨停池 2026-11-30、跌停池 2026-11-27）",
        "  - 四面板截止日不一致：zt=2026-11-30、zbgc=2026-11-30、dtgc=2026-11-27"
        "（11-30 已问·当日零行）、strong=2026-11-30（如实标注）",
        "  - 名单在它的节律内：月度网格，下一次换仓在 2026-11-30 之后的下一个月首交易日。",
        "  - 出处：`results/book_pair_rebalance.json`｜cutoff 2026-11-30"
        "｜generated 2026-12-01T00:45:29+08:00｜窗口 2020-01-03~2026-11-30（1673 bar·两书重叠段）",
        "- **结论先行**：规则说转债那半边该待在现金 —— 依据是上一个月底（2026-10-31）读到的"
        "标签 **rich**，它管到 2026-11-30；下一次拍板 2026-11-30",
        "  - 今天的读数：可转债市场转股溢价率中位数 **62.84%**（2026-11-30），处在第 97.3 百分位",
        "  - 出处：`results/book_pair_cushion_regime.json`｜cutoff 2026-11-30"
        "｜generated 2026-12-01T00:47:49+08:00｜窗口 2020-02-29~2026-11-30",
        "- **这笔钱里有多少是溢价**：溢价面零行（空面不冒充有读数）——今天不印数",
        "- **这一腿要不要换成更便宜的**：溢价面今天读不到——今天不印数",
        "- **这张票会不会被自己的规矩喊停**：执行闸面未产出（缺面不读 0）——今天不印数",
    ])
    p16 = page(day="2026-11-30", bar="2026-11-30", prior="2026-11-29", amount="0") + "\n" + _p16_extra
    c16 = census(d16, p16)
    dc16 = c16["date_claims"]
    _f16 = sorted({r.get("field") for r in dc16.get("claims") or []})
    leg("L16 the 2026-12-01 page's dates are read, not left unmapped (r2346)",
        dc16.get("n_unmapped") == 0 and dc16.get("n_mismatch") == 0
        and "pair_rebalance.cutoff" in _f16 and "cb_sleeve_today.decided_at" in _f16
        and "risk_tape.panels.dtgc.cutoff" in _f16,
        "unmapped=%s mismatch=%s fields=%s"
        % (dc16.get("n_unmapped"), dc16.get("n_mismatch"), _f16[:12]))
    leg("L16b the honest no-number form is counted apart, and the page is green",
        c16["printed"]["n_honest"] >= 3 and c16["printed"]["n_undated"] == 0
        and c16["verdict"] == "PRINTED_DATES_AGREE",
        "%s honest=%s undated=%s"
        % (c16["verdict"], c16["printed"].get("n_honest"), c16["printed"].get("n_undated")))
    _p16_liar = p16 + "\n- 我算到 62.84%——今天不印数"
    c16b = census(d16, _p16_liar)
    leg("L16c a line that prints a number AND says 今天不印数 is debt, not honest (r2346)",
        c16b["verdict"] == "PRINTED_BUT_UNANCHORED"
        and c16b["printed"]["n_undated"] == 1,
        "%s undated=%s" % (c16b["verdict"], c16b["printed"].get("n_undated")))
    leg("L16d the unread line is NAMED in the sentence, not only counted (r2226)",
        "我算到 62.84%" in c16b["sentence"], c16b["sentence"][:120])
    d16c = dict(d16)
    d16c["pair_rebalance"] = dict(d16["pair_rebalance"], bar_last="2026-11-27")
    c16c = census(d16c, p16)
    leg("L16e a date the face does not carry is a mismatch, not a silent pass (r1471)",
        c16c["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "pair_rebalance.bar_last"
                for r in c16c["date_claims"].get("mismatches") or []),
        "%s mismatches=%s" % (c16c["verdict"],
                              [(r.get("field"), r.get("date"), r.get("expected"))
                               for r in c16c["date_claims"].get("mismatches") or []]))

    # L17 (r2466) ②'s cap sentence: "asof" is the cap face's own priced_on, and the account
    # books are deliberately a bar behind the page -- so the honest check is that the sentence
    # quotes the day that face carries, not the page's yardstick.  Pinned both ways: a face
    # one bar back is green, a face that carries another day is a mismatch on its own field.
    d17 = doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12")
    d17["cap_vs_book"] = {"priced_on": "2026-11-12"}
    p17 = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234") + "\n" + (
        "  - 注：该对账面按政体态 asof 2026-11-12 计价，与本页当前态不同（如实标注，未外推）")
    c17 = census(d17, p17)
    leg("L17 a cap face one bar behind the page is read against its own priced_on, not today",
        c17["verdict"] == "PRINTED_DATES_AGREE"
        and any(r.get("field") == "cap_vs_book.priced_on"
                for r in c17["date_claims"].get("claims") or []),
        "%s claims=%s" % (c17["verdict"],
                          [(r.get("field"), r.get("date"), r.get("expected"))
                           for r in c17["date_claims"].get("claims") or []][-3:]))
    d17b = dict(d17)
    d17b["cap_vs_book"] = {"priced_on": "2026-11-11"}
    c17b = census(d17b, p17)
    leg("L17b a cap asof the face does not carry is a mismatch, not a silent pass",
        c17b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "cap_vs_book.priced_on"
                for r in c17b["date_claims"].get("mismatches") or []),
        c17b["verdict"])

    # L18 (r2466) ③'s per-member LAGGED row names the minute-feed bar it holds, keyed by
    # symbol (r1893).  Two members, two bars: reading by position would pass the wrong one.
    d18 = doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12")
    d18["intraday"] = {"rows": [
        {"symbol": "510050", "latest_bar": "2026-11-13 10:15:00"},
        {"symbol": "511010", "latest_bar": "2026-11-12 10:15:00"}]}
    p18 = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234") + "\n" + (
        "  - 510050：2.897（+0.07%·LAGGED·bar 2026-11-13 10:15:00·lag 333.3min）") + "\n" + (
        "  - 511010：2.897（+0.07%·LAGGED·bar 2026-11-12 10:15:00·lag 333.3min）")
    c18 = census(d18, p18)
    leg("L18 LAGGED rows are read against their own symbol's bar",
        c18["verdict"] == "PRINTED_DATES_AGREE"
        and {r.get("field") for r in c18["date_claims"].get("claims") or []}
        >= {"intraday.rows[symbol=510050].latest_bar",
            "intraday.rows[symbol=511010].latest_bar"},
        "%s fields=%s" % (c18["verdict"],
                          sorted({r.get("field") for r in c18["date_claims"].get("claims") or []})))
    d18b = dict(d18)
    d18b["intraday"] = {"rows": [{"symbol": "510050", "latest_bar": "2026-11-12 10:15:00"}]}
    c18b = census(d18b, p18)
    leg("L18b a LAGGED bar the row does not carry is a mismatch",
        c18b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "intraday.rows[symbol=510050].latest_bar"
                for r in c18b["date_claims"].get("mismatches") or []),
        c18b["verdict"])

    # L19 (r2466) ⑥'s "the denominator is not this session's NAV" sentence prints two days of
    # the premium face (the NAV's own date and the session it was read at).  r2403 also mapped
    # its "本场 <D>" to freshness.expected_bar, so on a day the premium face sits a bar behind
    # the panel the sentence was claimed twice and the second reading printed a mismatch.  The
    # sentence owns one pair of dates; this pins that a face one bar back is green.
    d19 = doc(day="2026-11-13", bar="2026-11-13", prior="2026-11-12")
    d19["etf_premium_choice"] = {
        "as_of": "2026-11-12",
        "stretched": [{"nav_evidence": {"sina_nav_date": "2026-11-13"}}]}
    p19 = page(day="2026-11-13", bar="2026-11-13", prior="2026-11-12", amount="1,234") + "\n" + (
        "  - **这句话的分母不是本场的净值**：净值日期 2026-11-13（本场 2026-11-12），"
        "所以上面的「多付 ¥8,461」是算术，不是今天能下的决心")
    c19 = census(d19, p19)
    leg("L19 the premium sentence's two dates are read once each, against the face that issued them",
        c19["verdict"] == "PRINTED_DATES_AGREE"
        and any(r.get("field") == "etf_premium_choice.as_of"
                for r in c19["date_claims"].get("claims") or []),
        "%s mismatches=%s" % (c19["verdict"],
                              [(r.get("field"), r.get("date"), r.get("expected"))
                               for r in c19["date_claims"].get("mismatches") or []]))
    d19b = dict(d19)
    d19b["etf_premium_choice"] = {
        "as_of": "2026-11-11",
        "stretched": [{"nav_evidence": {"sina_nav_date": "2026-11-13"}}]}
    c19b = census(d19b, p19)
    leg("L19b a premium session the face does not carry is still a mismatch",
        c19b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "etf_premium_choice.as_of"
                for r in c19b["date_claims"].get("mismatches") or []),
        c19b["verdict"])

    # L20 (r2784): the premium gate's provenance line prints two days -- the session it
    # priced and the day its prices were fetched. The fetch day used to land in the
    # unmapped bucket every morning after a 01:xx run; the rule reads
    # `etf_premium_gate.session` / `.fetched_at`. Moving the fetch day must turn the same
    # line red (a rule that only matched the shape and read no field would pass both
    # halves, r1471 family).
    d20 = doc(day="2026-11-14", bar="2026-11-13", prior="2026-11-13")
    d20["etf_premium_gate"] = {"session": "2026-11-13",
                               "fetched_at": "2026-11-14T01:48:16+0800"}
    p20 = page(day="2026-11-14", bar="2026-11-13", prior="2026-11-13") + "\n" + "\n".join([
        "- 出处：`results/etf_premium/PREMIUM-2026-11-13.json`"
        "（场 2026-11-13·取价 2026-11-14T01:48:16+0800·闸阈值是冻结常量）",
    ])
    c20 = census(d20, p20)
    dc20 = c20["date_claims"]
    leg("L20 the premium gate's fetch day is read, not left unmapped",
        dc20.get("n_unmapped") == 0 and dc20.get("n_mismatch") == 0
        and any(r.get("field") == "etf_premium_gate.fetched_at"
                for r in dc20.get("claims") or []),
        "unmapped=%s mismatch=%s fields=%s"
        % (dc20.get("n_unmapped"), dc20.get("n_mismatch"),
           sorted({r.get("field") for r in dc20.get("claims") or []})))
    d20b = dict(d20)
    d20b["etf_premium_gate"] = dict(d20["etf_premium_gate"],
                                    fetched_at="2026-11-13T01:00:00+0800")
    c20b = census(d20b, p20)
    leg("L20b a fetch day the field does not carry is a mismatch",
        c20b["verdict"] == "PRINTED_DATE_MISMATCH"
        and any(r.get("field") == "etf_premium_gate.fetched_at"
                for r in c20b["date_claims"].get("mismatches") or []),
        c20b["verdict"])

    print("live_usage_day_words selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1

def _safe_stdout():
    """The page carries U+00A5 (¥) inside quoted lines; a GBK console raises
    UnicodeEncodeError mid-report and the chain reads a crash as rc=1 (r1310).
    Keep the console's own encoding, only stop it from raising."""
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass


def main(argv):
    _safe_stdout()
    arg = (argv[1] if len(argv) > 1 else "run").strip()
    if arg in ("--selftest", "selftest"):
        return selftest()
    if arg == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
