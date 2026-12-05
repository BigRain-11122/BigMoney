# r2479 · Is the panel still being written, or has it settled?

Round: 2479 (bm-c) · 2026-12-04T23:1x+08:00
Trigger: smoke leg `product: astock_resid_veto_layer (published cutoff still
matches the panel frontier)` came back **red** in the 23:03 run:

```
STALE panel moved within the same day: face recorded 0.451 of names at
2026-12-04, sample now says 0.725 (sample 40 files)
```

## What the red actually was

Not a broken face, and not a face that merely needs a rebuild.

| measurement | value |
|---|---|
| panel files | 5,221 |
| names reaching 2026-12-04 | 3,844 (**73.8%**) |
| names still at 2026-12-03 | 1,368 (26.2%) |
| files written in the last 10 min | 118 |
| newest write | 5 s before the scan |
| writer | `update_astock_daily.py refresh` alive (pid 57604) |
| ETA to a full cross-section at the observed 11.8 files/min | ~139 min |

Method: tail-read of **every** file's last bar (no sampling), plus mtime
recency. Sampling stays the face's job — it must publish its own coverage.

The face is healthy by its own contract: `astock_resid_veto_layer.py selftest`
**17/17 PASS**. What is moving is its input.

So the two verbs the leg conflated:

* **rebuild now** → publishes a veto layer priced on 73.8% of names, which is
  exactly the defect r2379 wrote the coverage guard for, and the next chain pass
  would pay for the same rebuild again;
* **wait** → the cross-section settles, one rebuild prices the full panel.

## Deliverable

`Tools/panel_write_state.py` — answers that question from the panel itself,
without asking the collector:

| verdict | meaning | lever for the caller |
|---|---|---|
| `WRITING` | a file was written inside the recency window | do **not** judge a face priced on this panel; do **not** pay a rebuild |
| `QUIET_THIN` | nothing written in window, modal bar covers <95% | frozen but incomplete = a real defect / a thin day |
| `QUIET_FULL` | nothing written in window, modal bar ≥95% | price it; a stale face here is genuinely stale |
| `UNMEASURABLE` | no files, or >10% unreadable | never read this as "0% coverage" |

It also reports `eta_min` (missing names ÷ observed write rate) so a round can
say "wait ~2 h" instead of "retry until it looks right".

Evidence: `results/panel_write_state.bm-c.json`.

```
PANEL-WRITE-STATE WRITING names=5221 modal=2026-12-04 share=0.738
  written_10min=118 eta_min=138.8
```

## Selftest (18/18)

Every verdict has a leg, and three of them failed on the first run — kept here
because the failures are the interesting part of the contract:

* **L6** — a tail read can start mid-line; a 620-byte last row made the first
  implementation return a fragment of padding as if it were a date. The reader
  now grows its window until the last split element is a whole line.
* **L5** — a header-only file used to read as a bar literally called `date`;
  the first field must match `YYYY-MM-DD` or the file counts as unreadable.
* **L4** — an empty panel must not produce a 0% share.
* L1/L3d/L7 — "a rewrite pass is still a moving cross-section", and the recency
  window is the caller's, not a constant.
* L3e — `eta_min` is missing ÷ rate, checked against a 12/min fixture.

## Still open (clean window, not this round)

`repo_write_contention` reported **rc3 CONTENTION** at the head of this round
(two interactive peer hosts alive on bm-c), so the round landed only new files.
Deferred, in priority order:

1. Wire the `astock_resid_veto_layer` smoke leg (and the chain leg) to read
   `panel_write_state` — `WRITING` should close as `PENDING_SOURCE`, not red.
   That file is `smoke_test.py` / `Tools/s6_chain_bmc.py`, both shared.
2. When a round sees `QUIET_FULL` for this panel, run
   `python scripts/astock_resid_veto_layer.py run` once — 73.8% coverage is a
   real degradation of what the published face says today.

## Also this round

* `scripts/etf_book_day_delta.py --check` → **rc0** (`DATA_ADVANCED`,
  moved=12,078, unexplained=0) — the red was the CEO page being rebuilt after
  this face priced it (r1834 ordering), healed by one run.
* `knowledge/METHODOLOGY_ASSETS.md:18745` carried `0x1b` where the letter `e`
  belonged (`面（\x1btf_book_ahead_day_weight）`, r2478's own card written
  through an escape path). Restored the letter; `card_text_hygiene.py scan` =
  **556 files, 0 control characters, 0 eaten prefixes**.
