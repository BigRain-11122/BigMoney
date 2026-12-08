# QA — S6 chain resident-red attribution (r2628, bm-c)

**Question this answers.** `s6_chain_resume.py status` prints `resident_red=5`. Every
round since 2624 reported that count and a different set of names, and the next round
could not tell whether the reds were (a) a source that is really down, (b) an upstream
face this same chain has not written yet, or (c) a defect in our own code. Remediation
is opposite in each case: wait, reorder, or fix.

**What was built.** `Tools/s6_red_attrib.py` — reads the red rows from the chain's own
`status` output (same judge, not a copy), reads each leg's *check* half out of the
chain's `LEGS` table (via `ast`, because the table is 4,000 lines of tuples with comment
blocks and a regex that silently returns 0 legs looks exactly like "no reds"), runs that
check alone with a timeout, then reads the bucket off the leg's own words.

**Charter checklist (this company's face)**

| # | item | evidence |
|---|------|----------|
| 1 | the tool runs on this host | `run` rc0, 13.6s total for five legs |
| 2 | it says something decision-shaped | verdict `ALL_ATTRIBUTED`, `needs_a_look=[]` |
| 3 | the judgment comes from the leg, not from us | every row carries the leg's `tail` verbatim |
| 4 | no shared face was written by this round | the tool writes only its own `--json` face |
| 5 | a check that writes is called out | `wrote` lists mtimes that moved during the check |
| 6 | a refresh-only leg is never re-run | `update_repo` = `--takeover` → bucket `NOT_A_CHECK` |
| 7 | selftest covers the failure modes that actually happened | 12/12, incl. the lower-case `stale:` bug found live |
| 8 | `check` is honest about a missing or foreign face | rc1 with reasons |
| 9 | read-only: no engine, no network, no admission | pure subprocess of declared check halves |
| 10 | the artifact is on disk and re-runnable | `results/s6_red_attrib.bm-c.json` |

**Result on 2026-12-08 23:36 (+08:00)**

| leg | chain rc | re-ask rc | bucket | why (the leg's words) |
|-----|---------|-----------|--------|------------------------|
| `lane_source_truth` | 3 | 3 | SOURCE_DOWN | `moneyflow SOURCE_DOWN panel_tail=2026-11-20 expected=2026-12-08 ... 40 of 40 logged lines are source-failure verbs` |
| `update_repo` | 2 | — | NOT_A_CHECK | single command `--takeover`; re-running it here would *be* the refresh |
| `etf_book_atlas_family` | 2 | 2 | UPSTREAM_MISSING | `stale: 8 of 11 arm faces are not on world 432dfe8c4783e23d (bar 2026-12-08)` |
| `etf_book_phase_atlas_arms` | 2 | 2 | UPSTREAM_MISSING | `face is stale: MIXED_WORLDS -- 8 arm face(s) priced on another panel` |
| `etf_book_buffer_floor` | 2 | 2 | UPSTREAM_MISSING | `floor is stale: priced on cutoff '2026-12-07' -- a source face is priced later` |

**The decision this buys.** None of the five is a defect. Three are the chain's own
`etf_book_*` families waiting for their arm faces, which is exactly what the running
chain is producing (`done=211→218/510` while this round ran); one is the moneyflow
source that r2594/r2575 already characterized as refused-but-reachable and today
genuinely down; one has no read-only half to re-ask. So the right move for the next
round is **not to touch any of them** and to re-ask this same face after the chain
finishes — if a red survives the chain with the same words, *then* it is a defect.

**Two bugs this tool found in itself, both kept as selftest legs**

- L11: the legs write `stale:` in lower case. A capital-only word list read three
  stale faces as `UNEXPLAINED` and would have sent the next round hunting a defect
  that is not there. Matching is now case-insensitive.
- L12: `lane_source_truth --check --json <path>` writes that path *by design*, and the
  first version called it `WRITE_IN_CHECK`. A leg with an explicit output path is no
  longer flagged; a leg without one still is.

**Not verified (honest)**

1. The buckets are word tests: a leg that fails for a reason it does not name lands in
   `UNEXPLAINED`, and today that set is empty only because all five named a reason.
2. `NOT_A_CHECK` means "could not be re-asked without doing a refresh", not "no reason
   for its rc".
3. This ran while the chain was writing (`done` moved 211→218), so a leg whose inputs
   the chain rewrote mid-round may report a different reason next time.
4. Nothing was fixed; this face only prices the reds.
