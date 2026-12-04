# QA — three orphan faces wired as chain legs (r2453)

Product: `Tools/s6_chain_bmc.py` gains three legs; `scripts/capacity_caveat_drift_audit.py`
gains `--check`; `scripts/etf_book_month_concentration.py` gains a panel-freshness leg.

## What was wrong

Three faces had been publishing for rounds with no leg of their own (r1282 orphan class).
An orphan face is worse than a missing one: nothing re-derives it, so it freezes at the bar
it was built on while every reader quotes it as today's reading.

Worse, `etf_book_month_concentration.check()` re-derived only *its own* rows — criteria echo,
identity gap, verdict band. That is a closed loop: it can say "the file disagrees with itself"
but never "the file is behind the panel" (r1850 / r2324 class). Wiring it unchanged would have
made the orphan gap look closed while the freeze continued.

## What changed

| file | change |
|---|---|
| `Tools/s6_chain_bmc.py` | three legs, all check/run pairs, placed immediately after `capacity_edge` (their producers are above: YEAR-GATE, capital_marginal_road, capacity_edge) |
| `scripts/capacity_caveat_drift_audit.py` | `--check` added; verdict predicate extracted to `verdict_from(doc)` so run() and check() read one ruler |
| `scripts/etf_book_month_concentration.py` | `check()` now asks the panel from outside the face via `etf_book_cohort_age.panel_last_bar_probe()/is_stale()` |

`etf_book_year_boundary.check()` already had the outside-the-face freshness leg
(`C.panel_last_bar_probe`), so nothing was added there.

## Evidence

- chain selftest: **19/19 PASS**, including `check-only legs declare a refresh (n=201)`.
- three new legs, live: `--only=…` → **3/3 rc0** (1.3s / 1.3s / 0.1s on settled faces).
- `capacity_caveat_drift_audit --selftest`: PASS, and its behaviour legs drive the real
  `check()` — missing face → rc3; edited verdict → rc2 CHECK FAILED; inconsistent
  pass_rate → rc2; moved picks → rc3 STALE; moved caveat sentences → rc3 STALE.
- `etf_book_month_concentration --selftest`: **11/11**, two new legs drive the real `check()`:
  a copy stamped `2000-01-03` → rc3 STALE, the published face itself → rc0.
- refresh path measured, not assumed: `capacity_caveat_drift_audit run` launched detached
  08:58:48, face rewritten 09:01:29 (**~161s**); re-check rc0 with the same verdict and
  60/60 on both ADV conventions. Default leg budget is 900s, so the refresh fits with room.
- honesty: an earlier foreground attempt of the same `run` was cancelled by the tool at 5 min
  with no output (panel build slower under the in-flight astock refresh); both observations
  are recorded rather than the faster one alone.

## Not done (honest)

- full chain not run: round-2453 slice stopped at **15/460 legs (all rc0)** when the host
  cancelled the command after five minutes of silence. The rest is unchanged from r2452.
- adding three legs to the table moves the live count 457 → 460, so r2452's interrupted
  journal no longer matches by index (`JOURNAL_N_DIFFERS`); r2453 starts a fresh record
  instead of resuming a shifted one.
- no smoke run this round (~950s); the new guards carry their own behaviour legs.
