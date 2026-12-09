# r2679 — the chain slice now survives an agent shell (and why two earlier slices did not)

## The defect this round set out to close

r2678 lost two slices, both started in the foreground of an agent tool call:

| attempt | budget | outcome |
| --- | --- | --- |
| slice 102–111 | 300s | paid 10 legs, then killed mid-slice |
| slice 112… | 120s | killed on the FIRST leg, zero journal rows |

The r2678 note blamed "leg 112 takes >5min". That is half the story. The other half is
mechanical: a slice started as a child of the tool shell dies with it (job object), so
**any** leg longer than the shell's silence budget loses the whole slice, not just that leg.

## Three launch forms tried this round, in order

1. `pythonw Tools/s6_chain_resume.py run --round 2679 …`
   → process gone within seconds, **no transcript, no journal row**. Under `pythonw`
   `sys.stdout` is `None`, so the first `print()` raises and the run dies silently.
   This is why "pythonw detaches" (r2677) appeared to work only when something else
   re-established the streams.
2. Same with `=`-form flags (`--round=2679 --max-legs=60 --budget-sec=600`, r2422 law)
   → still gone in seconds for the same stdout reason. The flag form is necessary but
   was not the blocker.
3. `pythonw Tools/run_chain_detached.py <out> <round> <max_legs> <budget_sec>`
   → **works**: the wrapper keeps a real transcript and shows the child's exit code.

## What the wrapper does

`Tools/run_chain_detached.py` is modelled on `Tools/run_smoke_detached.py`:

* started by `pythonw`, so the caller has no console at all (zero-window law);
* reaps ONE console `python.exe` child with `CREATE_NO_WINDOW`, so the child can print
  while nothing can flash;
* writes both streams to the transcript path it is given, prefixed with the exact argv
  (`CHARGE …`) and suffixed with the child's rc (`EXIT n`).

## First live catch — the tool refused, and said so

First charged run (round 2679) returned, verbatim:

```
resume: round=2679 verdict=NO_RUN pending=514
refusing: no full-chain chain_start for round 2679 in the journal; start the chain (Tools/s6_chain_bmc.py) or pass the round that did
EXIT 3
```

So `resume` may only continue a round that already has a full-chain `chain_start`; this
round's real chain round is **2676**. Re-charged with 2676 and the runner took the slice.
Under the old foreground form that rc3 would have been invisible — the previous rounds
could only see "nothing happened".

## State at close (honest)

* runner charged the 2676 slice at 04:55:12 (60 legs, 600s budget); it is **detached**
  and still alive at close;
* the slice is sitting on leg 110 `scripts/etf_book_pre2020.py refresh` — pid 7296,
  ~222s CPU / 2.0 GB RSS after 9 minutes. That is the same long leg r2678 named; it is
  legitimate work, not a hang (its own result `results/etf_book_pre2020.json` is from
  2026-12-08, i.e. the refresh has something to rewrite);
* therefore **zero legs completed this round**. Journal still done=109/514.
  No leg is claimed as paid that did not write a journal row.

## What this buys the next rounds

Slice loss moves from "lose the whole slice" to "lose at most the leg in flight", and the
transcript is readable afterwards, so a refusal (rc3) is now evidence instead of silence.

Usage:

```
pythonw Tools/run_chain_detached.py results\_s6chain_r<round>.out.txt 2676 60 600
```

Liveness is read from the child pid and the chain journal, never from the transcript's
existence alone (r2445).
