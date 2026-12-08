# CB gate -- seven witnesses, or one bar printed seven times?

Face: `scripts/cb_gate_floor_narrow_witness.py` | result: `results/cb_gate_floor_narrow_witness.json` | cutoff **2026-12-07** | generated 2026-12-08T11:29:06

## The question

`cb_gate_floor_occupancy` (r2601) and `cb_gate_floor_witness` (r2602) treat the kill window as one object with two sounds: an **empty band** (0.80) that sets the upper edge and seven **non-empty bands** (0.75..0.45) that set the lower edge. r2602 audited the empty band's witnesses. It never asked the seven bands a question they have to answer together: **are they seven pieces of evidence, or one piece of evidence printed seven times?**

It matters because ``arm_b_verdict`` sets ``lo = min(-maxdd over the seven bands)``. If all seven maxdds are the same number, then ``min`` is not selecting the *shallowest* band -- it is selecting the **only** hole there is. Seven cells agreeing to thirteen decimals is not seven witnesses.

## Verdict

**SEVEN_BANDS_ARE_ONE_BAR**

* the seven bands name **1 distinct trough bar** and **1 distinct peak bar** (maxdd spread **8.882e-14pp**) -- one bar, not seven.
* the lower-edge bar is **2021-02-08**, falling from a **2020-10-26** peak (**74 bars**, **-20.99%** on the book).
* audit of that bar: **WITNESS_IS_NOT_A_MARKET_DAY** -- the cross-section's median return is at the 48.3 percentile, not the bottom 5%.
* across the episode, all eight cells print the **same close-to-close return on every bar** (max spread 4.441e-14%): one book, not eight books that happen to bottom out together.
* **what the market did over the same bars**: the panel's own median name compounded **-14.58%** over 75 bars, against the book's **-20.99%** -- the book gave up **6.41pp more** than the market. The lower edge is not where a market crashed; it is where **this book bled while the market was merely soft**.

### The two edges are different animals

| edge | bar | what the cross-section did | what it means |
|---|---|---|---|
| upper | **2018-10-18** | real crash day (r2602 audit) | a market-wide crash: the floor's *ceiling* is the day everyone sold |
| lower | **2021-02-08** | WITNESS_IS_NOT_A_MARKET_DAY (percentile 48.3) | the book's own bleed: after 74 bars the book is down **20.99%** while the market is down only **14.58%** |

A window whose **upper** edge is a market crash and whose **lower** edge is a book-specific bleed is not a place the market carved out. It is the distance between **what the market can do to a book** and **what this book can do to itself**. That distance is real -- and it is a property of the book, not of the market, which is why the same 1.32pp window need not mean the same thing on a different book.

### Does the structure survive deleting the bar?

| | window | bands still one bar |
|---|---|---|
| as published | 20.9939..22.3173pp (1.3234pp) | True |
| delete 2021-02-08 | 20.5477..22.3173pp (1.7697pp) | True |

Deleting the bar moves the **lower** edge from 20.9939pp to 20.5477pp -- the window widens from 1.3234pp to 1.7697pp. **The window does not collapse; it widens.** That is the expected direction: the lower edge is the *shallowest* hole among the seven bands, and carrying the bar over shallows exactly that hole. Crucially the seven bands **still share one trough bar** after the deletion (**2021-02-05**): the structure is not one bar deep, it is **one book's continuous bleed**, and pulling any single day out of it leaves the other six bands sitting on the same prior high.

## What this adds, and what it does not

* it names the lower-edge bar by date, and shows the seven bands never separate across the whole 74-bar episode (same peak bar, same trough bar, same daily return to 1e-9%);
* it separates the **two natures** of the two edges: one is a market crash, the other is a book-specific bleed -- a distinction the parent face could not make from its own numbers;
* it re-derives the window with the bar deleted and **re-checks** whether the seven bands still share a bar, rather than asserting survival;
* it does **not** select a floor, write a ledger row, or touch a SEED: witness audit only -- nothing selected, no ledger row, no SEED, no cell becomes a rule
