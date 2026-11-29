# Round identity (bm-c)

Four faces answer "which round is this machine on" and nothing compares
them; the S6 chain names its evidence after one of them. This page is
rendered from `results/round_identity.json` by
`python scripts/round_identity.py`, and `--check` refuses a hand-edited
digit.

<!-- round-identity:begin -->
| source | value | reads it |
|---|---|---|
| commit series (`round N:`) | 2281 | the round driver |
| round report headers | 2282 | the human face |
| `state-bm-c.json` round_no | 2275 (lag -6) | chain fallback, smoke |
| heartbeat round / round_no | 2275 / 2275 | fleet audit |
| heartbeat current task | r2240：竞争归属面——把「谁写的共享面」变成可核的表 | any reader of what we are doing |
| chain progress last start | 2227 | the chain's own record |

verdict: **DAMAGE**

a chain run that omits the round number would stamp its record `_r2275...` while this round is 2282 -- 7 round(s) of evidence under the wrong name.

chain records on disk: 814 -- ok 633 / stale 76 / ahead 105 / undatable 0.

a record is `stale` when its filename names a round that had already been
committed over by the time the file was written -- the state-ledger
fallback's signature, and the only direction this face grades. Names ahead
of the series are printed (105) but not graded: records are written before
their own commit and the series has gaps.
<!-- round-identity:end -->

## What is damage, and what is not

A ledger that lags under contention is correct: the peer holds the shared
faces, and the rounds that skipped the bump say so in their own report.
The face therefore grades three different things separately --

1. **lag** (state/heartbeat behind the round series) -- a warning, not a
   defect, *provided* the newest round report names who holds the ledger.
2. **damage** (an artefact stamped with a round that was not in effect when
   it was written). The test is mechanical: take the record's own write
   time (commit date if tracked, mtime otherwise), ask the commit series
   which round was in effect then, and compare it with the number in the
   filename. Anything else is a lag; this is the signal.
3. **contradiction** (the commit series and the report series name
   different rounds). Two authorities, one of them wrong: refuse to heal
   and refuse to claim green.

## Why the chain's fallback is the risk

`Tools/s6_chain_bmc.py` reads `state-bm-c.json` only when no round number
is on the command line. That makes a stale ledger invisible: the run looks
normal, the file looks normal, and the only wrong thing is a four-digit
number inside a filename that a later reader will trust. Passing the round
explicitly (`python Tools/s6_chain_bmc.py 2282 --all`) removes the doubt;
the `next` subcommand prints it.

## Not done here

* no chain leg and no smoke leg: this round is a contention round (new
  files only), and both of those are shared faces.
* the ledger is not bumped on this round either -- `heal --confirm` is the
  command, and it refuses under DAMAGE / CONTRADICTION / UNKNOWN.

generated 2026-11-29T18:31:49 · evidence_cutoff 2026-11-29
