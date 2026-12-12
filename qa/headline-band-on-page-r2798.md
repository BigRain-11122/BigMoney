# r2798 · the book headline now prints its band on the CEO page

**Problem (r2787, still live on the 2026-12-12 page).** The page quotes the
book's published headline -- CAGR 11.42% / Sharpe 1.125 / drawdown -10.21% --
inside the idle-cash block. r2787 proved those three numbers are ONE draw of
twenty starts inside a single 20-bar rebalance cycle: CAGR 4.12-12.68%
(median 9.14%, published rank 0.65), drawdown -21.63..-8.60% (published -10.21%
is the 3rd shallowest of twenty, rank 0.85), and 16/20 starts print a negative
worst year. A point printed without its band reads as a measurement.

**Change.** `scripts/ceo_live_usage.py` reads
`results/etf_book_headline_phase_band.json` and appends one bullet directly
under that line. Every printed number is derived at render time from the face
(dists/published/published_rank/rows); nothing is hard-coded. If the face is
missing or unreadable the bullet says so ("today does not print the band")
instead of silently dropping the caveat -- fail-closed, not fail-silent.

**Drivers.** The face had gone green in r2787 with no chain leg and no smoke
leg (the r1282 shape). This round:
- `Tools/s6_chain_bmc.py` +3 legs (`etf_book_headline_phase_band`,
  `cb_dual_low_seasoning`, `etf_book_no_trade_band`), inserted BEFORE
  `ceo_page_answer_book` -- the page leg writes the page that now quotes the
  band (r2766: a reader face must sit after its producer).
- `smoke_test.py` +6 legs (each face: selftest on synthetic rows + check that
  re-derives the published numbers from the face on disk).

**Evidence.**
- page run rc0 (state=RED rung=RED cap=20% heat=COOL, 6 members);
- `live_usage_day_words check` rc0: 196 dates / 160 rules / 0 undecidable /
  0 unmapped (the new bullet carries no date, so nothing new to claim);
- `ceo_live_usage check` rc0: page at least as new as all 59 quoted faces;
- `s6_chain_bmc --selftest` 20/20;
- live-fire 5 legs rc0 in 3.2s total: headline_phase_band 0.2s CHECK OK,
  cb_dual_low_seasoning 0.1s CHECK OK, no_trade_band 1.2s CHECK OK,
  ceo_page_answer_book 0.2s OK, ceo_live_usage 1.5s page written;
- the three selftests the new smoke legs will run: 19/19, 15/15, 20/20.

**Self-caught.** The first patch anchored on a continuation line of the
multi-line `L.append("    - 出处：...".format(` call, so the new block landed
inside the call and py_compile failed at `try:`; the compile guard rolled the
file back and the patch was re-anchored on the blank-line boundary.

**Not done.** The 935-leg smoke suite was not re-run (its 00:06 summary is
still the last); the six new smoke legs are not yet inside it; the ~74 other
reds were not chased. Chain is now 567 legs (564 + 3).
