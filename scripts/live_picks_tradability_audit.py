"""Independent tradability audit of the live ETF-book picks (R5 seat, second implementation).

What this is for
----------------
Every other face in this repo prints the book's *returns*.  This one asks the
question a reader of the CEO page actually asks about the recommendation row:

    "these five symbols, on the published as_of date -- can money buy them, and
     are they the asset class the book says they are?"

It re-implements, from the raw `data/daily/<sym>.csv` files and nothing else:

  * last bar date per pick  (must equal the face's `as_of`, else the pick was
    priced on an older bar than the page claims -- r1788 / r2386 family)
  * 20-day mean traded amount in CNY, and the implied book size at 5% / 10% of
    that ADV (r2381 basis-family question: is the number same-ruler?)
  * a 60-day rolling annualised volatility from close-to-close log returns, and
    its median -- then the r2308 asset-class rule applied to it
    (med vol < 3% = money-market, < 8% = bond, else equity)
  * the largest single-day absolute return in the whole series, which is how the
    r2308 quote-flip defect (a 511030 that prints -90% and then +900%) shows up

It deliberately does NOT import `etf_composite_pf` / `etf_equity_alpha`: the
point of a second implementation is that it cannot inherit the first one's
classification or flip-repair mistakes.

Usage
-----
    python scripts/live_picks_tradability_audit.py run       # write results json
    python scripts/live_picks_tradability_audit.py check     # compare to disk
    python scripts/live_picks_tradability_audit.py --selftest

Exit codes: 0 = audited and all picks certified, 3 = audited but at least one
pick fails a check (honest red, no rewrite of any published face), 2 = the
upstream face or panel is unusable (nothing to audit).
"""

from __future__ import annotations

import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULTS_DIR = os.path.join(ROOT, "results")
UPSTREAM = os.path.join(RESULTS_DIR, "etf_nobond_vt.json")
OUT = os.path.join(RESULTS_DIR, "_r_live_picks_tradability.json")

ADV_WINDOW = 20
VOL_WINDOW = 60
MIN_ADV_CNY = 2.0e7          # the book's own liquidity gate, 20-day mean
MONEY_VOL = 0.03
BOND_VOL = 0.08
FLIP_ABS_RET = 0.35          # r2308 defect threshold
SPLIT_RATIOS = (2.0, 3.0, 4.0, 5.0, 8.0, 10.0, 20.0)
SPLIT_TOL = 0.02             # relative tolerance on the reciprocal ratio


def classify_jump(ratio: float) -> str:
    """Tell a clean share-split from a quote defect, using the price ratio only.

    A 2:1 split prints exactly (or very nearly) half the price the next morning;
    a vendor flip prints an arbitrary ratio and usually a broken OHLC (the open
    of the flip day is not on the same scale as the previous close).
    """
    if not (ratio > 0):
        return "UNEXPLAINED"
    for k in SPLIT_RATIOS:
        if abs(ratio * k - 1.0) <= SPLIT_TOL or abs(ratio / k - 1.0) <= SPLIT_TOL:
            return "SPLIT"
    return "UNEXPLAINED"


def _sym_file(sym: str) -> str:
    pre = "sh" if sym[0] == "6" or sym.startswith("5") else "sz"
    return os.path.join(DAILY_DIR, f"{pre}{sym}.csv")


def load_series(sym: str):
    path = _sym_file(sym)
    if not os.path.exists(path):
        return None
    dates, close, amount = [], [], []
    with io.open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = fh.readline().strip().split(",")
        idx = {k: i for i, k in enumerate(head)}
        need = ("date", "close", "amount")
        if not all(k in idx for k in need):
            return None
        for line in fh:
            parts = line.rstrip("\n").split(",")
            if len(parts) < len(head):
                continue
            try:
                c = float(parts[idx["close"]])
                a = float(parts[idx["amount"]])
            except ValueError:
                continue
            if c <= 0:
                continue
            dates.append(parts[idx["date"]])
            close.append(c)
            amount.append(a)
    if len(dates) < VOL_WINDOW + ADV_WINDOW:
        return None
    return dates, np.asarray(close, dtype=float), np.asarray(amount, dtype=float)


def rolling_vol_median(close: np.ndarray) -> float:
    """Median of the rolling 60-day annualised close-to-close volatility."""
    ret = np.diff(np.log(close))
    if ret.size < VOL_WINDOW:
        return float("nan")
    # every 60-day window, not just the last one: the class rule in r2308 is
    # about the instrument's typical behaviour, not about this week.
    vols = []
    for i in range(0, ret.size - VOL_WINDOW + 1, 5):
        w = ret[i:i + VOL_WINDOW]
        vols.append(float(np.std(w, ddof=1) * np.sqrt(252.0)))
    if not vols:
        return float("nan")
    return float(np.median(vols))


def class_by_vol(med_vol: float) -> str:
    if not np.isfinite(med_vol):
        return "unmeasured"
    if med_vol < MONEY_VOL:
        return "money"
    if med_vol < BOND_VOL:
        return "bond"
    return "equity"


def audit_pick(sym: str, as_of: str) -> dict:
    row = {"symbol": sym}
    ser = load_series(sym)
    if ser is None:
        row.update({"verdict": "NO_PANEL", "why": "no usable daily csv"})
        return row
    dates, close, amount = ser
    row["first_bar"] = dates[0]
    row["last_bar"] = dates[-1]
    row["last_close"] = round(float(close[-1]), 4)
    row["bars"] = int(len(dates))

    adv = float(np.mean(amount[-ADV_WINDOW:]))
    row["adv20_cny"] = round(adv, 1)
    row["book_at_5pct_adv_cny"] = round(adv * 0.05, 1)
    row["book_at_10pct_adv_cny"] = round(adv * 0.10, 1)

    ret = np.diff(np.log(close))
    row["max_abs_daily_ret"] = round(float(np.max(np.abs(ret))), 4) if ret.size else None
    jumps = []
    for i in range(ret.size):
        if abs(ret[i]) > FLIP_ABS_RET:
            ratio = float(close[i + 1] / close[i])
            jumps.append({
                "date": dates[i + 1],
                "prev_close": round(float(close[i]), 4),
                "close": round(float(close[i + 1]), 4),
                "ratio": round(ratio, 4),
                "kind": classify_jump(ratio),
                "volume_x": round(float(amount[i + 1] / amount[i]), 2) if amount[i] > 0 else None,
            })
    row["jumps"] = jumps
    row["flip_like_days"] = len(jumps)
    row["unexplained_jumps"] = [j for j in jumps if j["kind"] != "SPLIT"]

    med_vol = rolling_vol_median(close)
    row["median_60d_vol"] = round(med_vol, 4) if np.isfinite(med_vol) else None
    row["class_by_vol"] = class_by_vol(med_vol)

    fails = []
    if as_of and row["last_bar"] != as_of:
        fails.append("STALE_BAR: last bar %s != face as_of %s" % (row["last_bar"], as_of))
    if adv < MIN_ADV_CNY:
        fails.append("THIN: adv20 %.0f < gate %.0f" % (adv, MIN_ADV_CNY))
    if row["class_by_vol"] != "equity":
        fails.append("CLASS: vol rule says %s, book says equity" % row["class_by_vol"])
    if row["unexplained_jumps"]:
        fails.append("FLIP: %d unexplained |r|>%.0f%% day(s)"
                     % (len(row["unexplained_jumps"]), FLIP_ABS_RET * 100))

    row["fails"] = fails
    row["verdict"] = "CERTIFIED" if not fails else "FAIL"
    return row


def scan_panel() -> dict:
    """Count every >35% single-day price jump in data/daily and say what it is.

    The published face `results/etf_nobond_vt.json` reports `flips_repaired: 169`
    as one number.  This asks whether those 169 events are one phenomenon: a
    clean integer share split prints a reciprocal ratio (1/2, 1/3, 1/10) and
    lifts the unit count, while a vendor quote defect prints an arbitrary ratio.
    Both must be repaired to 0% return, so the repair itself is right either way
    -- but any face that computes a max daily move, a volatility or a drawdown
    on the *unrepaired* series inherits the difference.
    """
    files = sorted(f for f in os.listdir(DAILY_DIR) if f.endswith(".csv"))
    split_events, unexplained, per_symbol = [], [], {}
    for fn in files:
        path = os.path.join(DAILY_DIR, fn)
        sym = fn[:-4]
        try:
            ser = load_series_full(path)
        except Exception:  # noqa: BLE001 -- one bad file must not stop the scan
            continue
        if ser is None:
            continue
        dates, close, amount = ser
        if close.size < 3:
            continue
        ret = np.diff(np.log(close))
        hits = np.where(np.abs(ret) > FLIP_ABS_RET)[0]
        for i in hits:
            ratio = float(close[i + 1] / close[i])
            kind = classify_jump(ratio)
            ev = {
                "symbol": sym,
                "date": dates[i + 1],
                "ratio": round(ratio, 4),
                "kind": kind,
                "volume_x": round(float(amount[i + 1] / amount[i]), 2) if amount[i] > 0 else None,
            }
            if kind == "SPLIT":
                split_events.append(ev)
                per_symbol[sym] = per_symbol.get(sym, 0) + 1
            else:
                # is this defect in a symbol the book could actually hold?
                adv = float(np.mean(amount[-ADV_WINDOW:])) if amount.size else 0.0
                ev["adv20_cny"] = round(adv, 1)
                ev["last_bar"] = dates[-1]
                ev["in_gated_universe"] = bool(adv >= MIN_ADV_CNY)
                unexplained.append(ev)
                if ev["in_gated_universe"] and sym not in per_symbol:
                    per_symbol[sym] = 0
    # a ratio alone cannot separate a 10:1 conversion from a x10 vendor defect:
    # 511030 prints 10.495 -> 105.001 (looks exactly like 10:1) and then prints
    # the reciprocal four years later.  Two jumps on one symbol whose ratios
    # multiply to ~1 mean the series left its scale and came back -- that is a
    # defect, not a corporate action.
    by_sym = {}
    for ev in split_events + unexplained:
        by_sym.setdefault(ev["symbol"], []).append(ev)
    for sym, evs in by_sym.items():
        if len(evs) < 2:
            continue
        for a_i in range(len(evs)):
            for b_i in range(a_i + 1, len(evs)):
                a, b = evs[a_i], evs[b_i]
                if abs(a["ratio"] * b["ratio"] - 1.0) <= 0.05:
                    for ev in (a, b):
                        ev["kind"] = "FLIP_SCALE"
                        ev["paired_with"] = b["date"] if ev is a else a["date"]
    flip_scale = [e for e in (split_events + unexplained) if e.get("kind") == "FLIP_SCALE"]
    split_events = [e for e in split_events if e.get("kind") == "SPLIT"]
    unexplained = [e for e in unexplained if e.get("kind") != "FLIP_SCALE"]

    return {
        "files_scanned": len(files),
        "jump_threshold": FLIP_ABS_RET,
        "n_jumps": len(split_events) + len(unexplained) + len(flip_scale),
        "n_split": len(split_events),
        "n_unexplained": len(unexplained),
        "n_flip_scale": len(flip_scale),
        "n_unexplained_in_gated_universe": sum(1 for e in unexplained if e.get("in_gated_universe")),
        "symbols_with_split": len({e["symbol"] for e in split_events}),
        "splits": split_events,
        "flip_scale": flip_scale,
        "unexplained": unexplained,
    }


def load_series_full(path: str):
    """Load one csv by absolute path (same parsing rules as load_series)."""
    dates, close, amount = [], [], []
    with io.open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = fh.readline().strip().split(",")
        idx = {k: i for i, k in enumerate(head)}
        if not all(k in idx for k in ("date", "close", "amount")):
            return None
        for line in fh:
            parts = line.rstrip("\n").split(",")
            if len(parts) < len(head):
                continue
            try:
                c = float(parts[idx["close"]])
                a = float(parts[idx["amount"]])
            except ValueError:
                continue
            if c <= 0:
                continue
            dates.append(parts[idx["date"]])
            close.append(c)
            amount.append(a)
    if len(dates) < 3:
        return None
    return dates, np.asarray(close, dtype=float), np.asarray(amount, dtype=float)


def build() -> dict:
    with io.open(UPSTREAM, "r", encoding="utf-8") as fh:
        up = json.load(fh)
    live = up.get("live_picks") or {}
    as_of = live.get("as_of")
    picks = [p["symbol"] if isinstance(p, dict) else str(p) for p in (live.get("picks") or [])]
    if not picks:
        raise SystemExit("upstream face has no live_picks -- nothing to audit")

    rows = [audit_pick(s, as_of) for s in picks]
    bad = [r for r in rows if r.get("verdict") != "CERTIFIED"]
    # a book of N equal weights is capped by its *thinnest* name, not by the average
    binding = min(rows, key=lambda r: r.get("book_at_5pct_adv_cny") or 0.0)

    out = {
        "evidence_cutoff": as_of,
        "source_face": "results/etf_nobond_vt.json",
        "audit": "independent tradability + asset-class recheck of the live picks",
        "method": {
            "adv_window": ADV_WINDOW,
            "vol_window": VOL_WINDOW,
            "min_adv_cny": MIN_ADV_CNY,
            "class_rule": "median rolling 60d vol: <3% money, <8% bond, else equity (r2308)",
            "flip_threshold": FLIP_ABS_RET,
            "split_rule": "reciprocal ratio within 2% of 2/3/4/5/8/10/20",
            "imports_model_code": False,
        },
        "n_picks": len(rows),
        "n_certified": len(rows) - len(bad),
        "picks": rows,
        "binding_capacity_cny": round(binding.get("book_at_5pct_adv_cny") or 0.0, 1),
        "binding_symbol": binding.get("symbol"),
        "capacity_rule": "equal weight, each name <= 5% of its own 20d ADV; book size = 5 x the thinnest name",
        "panel_jumps": scan_panel(),
        "verdict": "ALL_CERTIFIED" if not bad else "PICKS_NEED_ATTENTION",
    }
    return out


def write() -> int:
    out = build()
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    print("live-picks tradability: %s  (%d/%d certified, binding %s ~%.0f CNY per 5%% ADV)"
          % (out["verdict"], out["n_certified"], out["n_picks"],
             out["binding_symbol"], out["binding_capacity_cny"]))
    for r in out["picks"]:
        print("  %s %-10s last=%s adv20=%.0f medvol=%s%s"
              % (r.get("symbol"), r.get("verdict", "?"), r.get("last_bar"),
                 r.get("adv20_cny") or 0.0, r.get("median_60d_vol"),
                 "" if r.get("verdict") == "CERTIFIED" else "  <- " + "; ".join(r.get("fails") or [])))
        for j in r.get("jumps") or []:
            print("      jump %s ratio=%s kind=%s volume_x=%s"
                  % (j.get("date"), j.get("ratio"), j.get("kind"), j.get("volume_x")))
    pj = out.get("panel_jumps") or {}
    if pj:
        print("panel: %d file(s), %d jump(s) = %d split + %d scale-defect + %d unexplained (splits on %d symbol(s))"
              % (pj.get("files_scanned", 0), pj.get("n_jumps", 0), pj.get("n_split", 0),
                 pj.get("n_flip_scale", 0), pj.get("n_unexplained", 0), pj.get("symbols_with_split", 0)))
        for e in pj.get("flip_scale") or []:
            print("      scale-defect %s %s ratio=%s paired_with=%s"
                  % (e["symbol"], e["date"], e["ratio"], e.get("paired_with")))
    return 0 if out["verdict"] == "ALL_CERTIFIED" else 3


def check() -> int:
    if not os.path.exists(OUT):
        print("STALE: face missing -> run")
        return 3
    fresh = build()
    with io.open(OUT, "r", encoding="utf-8") as fh:
        old = json.load(fh)
    if fresh.get("evidence_cutoff") != old.get("evidence_cutoff"):
        print("STALE: cutoff %s -> %s" % (old.get("evidence_cutoff"), fresh.get("evidence_cutoff")))
        return 3
    if fresh.get("picks") != old.get("picks") or fresh.get("verdict") != old.get("verdict"):
        print("CHECK FAILED: pick table differs on the same cutoff")
        return 3
    print("OK: %s, %d/%d certified" % (old["verdict"], old["n_certified"], old["n_picks"]))
    return 0


def selftest() -> int:
    legs = []

    def leg(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    # 1. class rule boundaries
    leg("class: 2% -> money", class_by_vol(0.02) == "money")
    leg("class: 5% -> bond", class_by_vol(0.05) == "bond")
    leg("class: 15% -> equity", class_by_vol(0.15) == "equity")
    leg("class: nan -> unmeasured", class_by_vol(float("nan")) == "unmeasured")

    # 2. rolling vol recovers a known constant-vol series
    rng = np.random.default_rng(7)
    n = 400
    daily = 0.01
    fake = 1.0 * np.exp(np.cumsum(rng.normal(0.0, daily, n)))
    got = rolling_vol_median(fake)
    want = daily * np.sqrt(252.0)
    leg("vol: constant 1%% daily -> ~%.1f%%" % (want * 100), abs(got - want) / want < 0.25,
        "got=%.4f want=%.4f" % (got, want))

    # 3. a flip-like day is counted (this is the r2308 defect shape)
    flipped = fake.copy()
    flipped[300] = flipped[299] * 0.10
    ret = np.diff(np.log(flipped))
    leg("flip: injected -90%% day is counted", int(np.sum(np.abs(ret) > FLIP_ABS_RET)) >= 1)

    # 4. a clean series reports zero flips
    leg("flip: clean series has no flip day", int(np.sum(np.abs(np.diff(np.log(fake))) > FLIP_ABS_RET)) == 0)

    # 4b. split vs defect discrimination
    leg("jump: 0.5 -> SPLIT", classify_jump(0.5) == "SPLIT")
    leg("jump: 0.3333 -> SPLIT", classify_jump(1.0 / 3) == "SPLIT")
    leg("jump: 0.1 -> SPLIT", classify_jump(0.1) == "SPLIT")
    leg("jump: 2.0 -> SPLIT", classify_jump(2.0) == "SPLIT")
    leg("jump: 0.4987 -> SPLIT (2%% tol)", classify_jump(0.4987) == "SPLIT")
    leg("jump: 0.87 -> UNEXPLAINED", classify_jump(0.87) == "UNEXPLAINED")
    leg("jump: 1.9 -> UNEXPLAINED", classify_jump(1.9) == "UNEXPLAINED")

    # 5. symbol -> file prefix mapping
    leg("path: 515300 -> sh", _sym_file("515300").endswith("sh515300.csv"))
    leg("path: 159207 -> sz", _sym_file("159207").endswith("sz159207.csv"))

    # 6. the upstream face is readable and has picks
    try:
        with io.open(UPSTREAM, "r", encoding="utf-8") as fh:
            up = json.load(fh)
        picks = (up.get("live_picks") or {}).get("picks") or []
        leg("upstream: live_picks present", len(picks) > 0, "n=%d" % len(picks))
    except Exception as exc:  # noqa: BLE001
        leg("upstream: live_picks present", False, repr(exc))

    bad = [n_ for n_, ok, _ in legs if not ok]
    for n_, ok, detail in legs:
        print("  %s %s %s" % ("PASS" if ok else "FAIL", n_, detail))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "--selftest":
        return selftest()
    if cmd == "run":
        return write()
    if cmd == "check":
        return check()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
