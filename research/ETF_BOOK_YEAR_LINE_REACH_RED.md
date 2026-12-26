# The two year_line_reach reds on 2026-12-26

Face: `etf_book_year_line_reach_red_probe`  ·  verdict **STALE_PARENT_READ_AS_CONTROL_MISMATCH**  ·  cutoff 2026-12-25

`results/etf_book_year_line_reach.json` on disk (asof 2026-12-26T22:36:29+0800) is the refusal variant the reach script's run() wrote when its control failed to reproduce the pair it stored: keys ['asof', 'cells', 'control', 'elapsed_sec', 'face', 'line_top2_share_max', 'published', 'verdict'], missing ['checks_frozen', 'evidence_cutoff', 'source_face'].

- refusal arithmetic (control vs the pair the refusal stored): d share 0.000156 (tol 5e-05), d cagr 0.04pp (tol 0.05) -> beyond=['SHARE'], reproduces=False
- against the gate that stands now (asof 2026-12-26T22:47:25+0800, cutoff 2026-12-25): d share 4.4e-05 (tol 5e-05) d cagr 0pp -> reproduces True
- the gate moved 656.0 s after the refusal was written
- the reach script's own check() on this face: rc=None raised=KeyError: 'checks_frozen'
- cells under today's frozen rules: passing=[], shape-ok-capacity-fail=['N3_R10_10bp', 'N5_R10_10bp'] -> REACHED_IN_SHAPE_NOT_IN_CAPACITY; best cell {'cell': 'N5_R10_10bp', 'top2_share': 0.656306, 'cagr_pct': 12.65}
- capacity floor 20000000 CNY: best cell 14199511 (71.0% of floor); the two shape-passing cells N3_R10_10bp 6283047 (31.4%), N5_R10_10bp 10471745 (52.4%)
- shape of the gap on the control book: give back 2.2556pp of 2025 (to 40.8071%), or lift 2026 by 0.9667pp (to 1.9581%) to reach the line 70.00%
- the accepted face at HEAD (asof 2026-12-11T07:53:39+0800, cutoff 2026-12-10): control share 0.708132, cagr 11.43%, word REACHED_IN_SHAPE_NOT_IN_CAPACITY
- capacity of the shape-passing cells vs that accepted face: N3_R10_10bp 14067921 -> 6283047 (-55.3%); N5_R10_10bp 12357242 -> 10471745 (-15.3%)

## What this is not
- this face reads two stored faces and the reach script's own constants (imported); it does not rebuild the panel or re-derive the 12 cells
- the refusal's published pair is what run() read at 22:36:29; that older gate file is gone -- the parent's age is inferred from the pair not matching the gate that stands now, plus the gate's later asof
- the share tolerance (5e-5) is the rounding half-step of the gate's own 4-decimal top2_share (0.7083); the control passes today 6e-6 inside it
- capacity is today's weakest live pick; the word did not move but the numbers did
- no repair is applied here: under repo contention this face only records the diagnosis; the guard belongs in a clean-window round
