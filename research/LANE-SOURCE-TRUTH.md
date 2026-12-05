# Lane source truth: the face that certifies itself can never say "I am behind"

`scripts/lane_source_truth.py` · `results/lane_source_truth.json` · first run 2026-12-06 r2493 (bm-c)

## What r2493 caught

At 02:19 this machine's own collector printed:

```
no-op: panel fresh
no_op_reason: panel cutoff 2026-11-20 covers complete-bar date 2026-11-20
```

`logs/moneyflow_refresh.log`, the same minute, read:

```
rank pass failed: page 1: RemoteDisconnected: Remote end closed connection without response -> exit 2 (nothing written)
rank pass failed: page 5: TimeoutError: The read operation timed out -> exit 2 (nothing written)
... 17 pages, all exit 2, all "nothing written"
```

Two facts, one lane: the panel holds bars to 2026-11-20, the official trading
day on this disk is 2026-12-04, the source closes every connection — and the
collector's own status envelope reports the lane as fresh.

The mechanism is exact, not vague: the envelope compares the panel's cutoff
**to the panel's cutoff**. That is the r1850 / r1935 / r2475 family again — a
face that re-computes only itself cannot say "I am behind", so nothing ever
pays the refresh, and the lane sits ten official days back while looking clean.

## What the tool does differently

It reads the three faces from three places that the lane does not own:

| face | where it comes from | why it is outside |
|---|---|---|
| panel | newest date column actually on disk | the data, not the claim about it |
| status | the collector's own envelope | what the collector says |
| log | terminal verbs of the last run | what the run did |

`expected` never comes from the lane at all. It is the max tail across the
local ETF calendar face (`data/daily/sh*.csv`) — the same master completeness
source every collector in this repo already uses for the 15:30 convention.

## Verdicts

- `PASS` panel tail == expected
- `BEHIND` panel tail < expected, last run did not fail
- `SOURCE_DOWN` last run's terminal verbs are network failures
- `SELF_CERTIFIED_FRESH` status calls its own cutoff complete while the panel is behind
- `UNMEASURABLE` no local calendar face, or a sample that opened nothing

`SOURCE_DOWN` is deliberately **not** spelled `STALE`. Under the r1850
contract only a `STALE` verdict earns a paid re-derive; paying this collector
again cannot fix a source that closes every connection, so the chain must not
blindly retry it. The word choice is the contract.

## First run (2026-12-06 02:3x)

| lane | verdict | panel tail | expected | log failure lines |
|---|---|---|---|---|
| astock_daily | PASS | 2026-12-04 | 2026-12-04 | 0 / 0 |
| etf_panel | PASS | 2026-12-04 | 2026-12-04 | 0 / 0 |
| moneyflow | **SOURCE_DOWN** | 2026-11-20 | 2026-12-04 | **38 / 40** |

## Honest limits (this tool can lie in the same way if you let it)

1. **The PASS is a sample, and it says so.** 40 of 5,221 `astock_daily` files
   and 40 of 936 `etf_panel` files were opened. The full-scan ruler is
   `scripts/data_lane_freshness.py certify` → `docs/data_lanes/TAIL_CERTIFICATION.md`,
   which at 01:24 certified `astock_daily` at **75.23%** (3,928 / 5,221). A
   sample can miss a laggard symbol; it cannot promote a sample to a panel
   verdict. The `why` string carries `sample N/M` for exactly this reason.
2. **`moneyflow` cannot be repaired from here at all** — not by this tool, not
   by rerunning the collector. The block is on the source side (EM refuses this
   machine's connections). The honest next step is a channel decision, not a
   retry: either find a source this machine can reach, or declare the lane
   `source_ended`. Retrying is the error this tool exists to stop.
3. **Today is Sunday.** 2026-12-04 is the correct newest bar; 12-05/12-06 are
   not trading days. The first reading of this round wrongly treated 12-05 as a
   missing Friday bar. The calendar face settled it in one line.
4. The tool is not yet wired into `Tools/s6_chain_bmc.py`. Until it is, nobody
   runs it but a round that remembers to.

## What to do next

- `moneyflow`: decide the channel, do not retry. Fallback per the 2026-10-16
  local-failure law (produce on an available channel, repair separately).
- `astock_daily`: the 1,293 symbols behind 12-04 are a collector-side job, and
  its expected-date gate needs the same outside ruler this tool has (its status
  envelope currently reads `settled_n` while `cutoff` is absent).
- Wire `--check` into the chain as a leg whose rc3 names the lane.
