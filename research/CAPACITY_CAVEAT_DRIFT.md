# A decision face told two readers two different things

r2425 bm-c · 2026-12-03 · evidence face `results/capacity_caveat_drift_audit.json`

## What was found

`results/capital_marginal_road.json` — the face that decides whether the next 179,702 CNY
belongs to the ETF book or to one IC carry lot — carries a first caveat whose two numbers
contradict the body of the same file:

| caveat prose | body of the same file |
|---|---|
| "The ETF book's **11.11%**" | `etf_detail.ann_pct` = **11.48** |
| the capacity line "holds on **4 of the last 60 sessions**" | `capacity.etf_pass_rate_pct` = **100.0** (60 of 60) |

The second one is not cosmetic. It is the half of the sentence that says *"so the marginal
yuan is priced at a rate the book cannot currently execute."* A reader who believes the
caveat concludes the ETF arm does not scale; the body of the same file says the 1% ADV line
never bound once in the window, i.e. it does scale to ~4.68M at the 1,000,000 CNY lens.

## Which side is true (recomputed from the raw panel, not from a repo face)

`scripts/capacity_caveat_drift_audit.py` rebuilds the same trade (5 names equal weight,
1,000,000 CNY lens, 200,000 per name) against each of the last 60 sessions' own ADV and
counts the passes under two conventions, because the answer must not depend on which
smoothing the gate happened to use:

| convention | window | passes | pass rate | worst reading |
|---|---|---|---|---|
| A = median of the slot's last 20 close×volume | 2026-09-02 → 2026-12-02 | 60/60 | 100% | 0.2492% |
| B = median of the last 20 values of the 20-bar rolling median | same | 60/60 | 100% | — |
| the capacity face's own summary | same | 60/60 | 100% | — |

Verdict: **CAVEAT_IS_STALE_THE_BODY_IS_RIGHT**. The worst session in the window is 0.2492%
against a 1.00% line — a quarter of the line, not four times over it. The "cannot currently
execute" clause is unsupported by any reading available on disk.

## Where the number came from

It is hand-typed prose. `scripts/capital_marginal_road.py` lines 201-205 write that caveat
as a string literal; nothing derives it, and nothing re-checks it when the capacity face
moves. The same block also carries the stale 11.11%. This is the r1850 / r1788 family again:
a number that lives in a sentence instead of in a face has no way to notice it went out of date.

## What the next round should do (this round could not)

Under the multi-host quiet law this round was restricted to new files, so the face and its
script were left untouched. The fix is two mechanical steps in `capital_marginal_road.py`:

1. derive the annuity rate from `etf_detail.ann_pct` instead of typing it;
2. derive the capacity sentence from `capacity.etf_pass_rate_pct` / `etf_sessions_measured`
   (or drop the sentence and point at `etf_book_capacity_edge`), so the caveat can never
   again say "4 of 60" about a face that measured 60 of 60.

Until that lands, the audit face is the citable answer to "which side of the caveat is true".

## Reproduce

```
python scripts/capacity_caveat_drift_audit.py selftest   # 2 checks, negative controls included
python scripts/capacity_caveat_drift_audit.py run        # CAVEAT_IS_STALE_THE_BODY_IS_RIGHT
```
