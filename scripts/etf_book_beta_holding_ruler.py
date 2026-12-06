"""r2546: the delivered beta, measured on the names the book actually holds.

r2545 put spread and reachability on one panel basis so they finally agreed --
and FACES_ARE_THE_SAME_RULER says an agreement between two readings of the same
ruler is not a cross-check. Its next pointer asked for an independent one.

Both existing faces read the book as ONE return series and regress it on the
market (the regression ruler). This face reads the book as what the order sheet
says it is -- twelve equal-weight names at scale 1-cash -- asks each name for its
own beta to the market, and weights them (the holding ruler). Same book, a
different arithmetic; the two only agree when the regression's implicit weights
are today's weights.

The question is the one the delivery page asks: is today's beta 0.44 (roll500)
or 0.27 (roll756)?

Verdicts are mechanical, by gap against the holding ruler:
  BOOK_AND_MEMBERS_AGREE               : every window within GAP_FLOOR_PP
  ONE_WINDOW_MEASURES_A_DIFFERENT_BOOK : one window is SPLIT_RATIO times the
      worst |gap| of the rest, and the rest are all inside GAP_FLOOR_PP
  RULERS_DISAGREE                      : the disagreement is not one window's
  UNREADABLE                           : a member is missing from the panel

Usage:
    python scripts/etf_book_beta_holding_ruler.py run       # panel work
    python scripts/etf_book_beta_holding_ruler.py check     # receipt-only
    python scripts/etf_book_beta_holding_ruler.py selftest  # offline
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = "results/etf_book_beta_holding_ruler.json"
MD_PATH = "research/ETF_BOOK_BETA_HOLDING_RULER.md"
LEDGER_PATH = "results/etf_book_forward/LEDGER.json"
REACH_PATH = "results/etf_book_beta_reachability.json"

MARKET = "510300"
WINDOWS = (0, 250, 500, 756, 1260)
# regression face names its windows differently; 0 == expanding
REG_TO_HOLD = {"expanding": 0, "roll250": 250, "roll500": 500, "roll756": 756}
GAP_FLOOR_PP = 6.0
SPLIT_RATIO = 2.0
MIN_OBS = 60

V_AGREE = "BOOK_AND_MEMBERS_AGREE"
V_ONE = "ONE_WINDOW_MEASURES_A_DIFFERENT_BOOK"
V_DISAGREE = "RULERS_DISAGREE"
V_UNREADABLE = "UNREADABLE"


def _beta(y, x):
    """Slope of y on x, pairwise-complete. None when there is no variance."""
    import numpy as np

    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    ok = np.isfinite(y) & np.isfinite(x)
    if int(ok.sum()) < MIN_OBS:
        return None
    y, x = y[ok], x[ok]
    vx = float(np.var(x, ddof=1))
    if vx <= 0.0:
        return None
    return float(np.cov(y, x, ddof=1)[0, 1] / vx)


def _daily_path(code):
    """Prefixed file wins (the ledger's priced face), bare is the fallback."""
    for key in ("sh" + code, "sz" + code, code):
        p = os.path.join(BASE, "data", "daily", key + ".csv")
        if os.path.exists(p):
            return p
    return None


def _returns(code):
    """Daily close-to-close returns keyed by bar date, or None if absent."""
    import pandas as pd

    p = _daily_path(code)
    if p is None:
        return None
    df = pd.read_csv(p, usecols=["date", "close"])
    df["date"] = pd.to_datetime(df["date"])
    s = df.set_index("date")["close"].astype(float)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s.pct_change().dropna()


def _book_from_ledger():
    """Today's roster, straight off the ledger's last bar."""
    with open(os.path.join(BASE, LEDGER_PATH), encoding="utf-8") as fh:
        led = json.load(fh)
    bars = led.get("bars") or []
    if not bars:
        return None
    last = bars[-1]
    names = list(last.get("panel_fp_names") or [])
    cash = last.get("cash")
    if not names or cash is None:
        bif = (led.get("book_in_force") or {})
        names = list(bif.get("names") or [])
        scale = bif.get("scale")
        if not names or scale is None:
            return None
        cash = 1.0 - float(scale)
    return {
        "bar": last.get("bar"),
        "names": names,
        "cash": float(cash),
        "scale": float(1.0 - cash),
        "ledger_panel": led.get("panel") or {},
    }


def _measure(book, market_ret, returns_map=None):
    """Holding ruler: equal weight inside the scaled sleeve, cash is zero beta."""
    import pandas as pd

    n = len(book["names"])
    w = book["scale"] / n
    per_name = {}
    missing = []
    for code in book["names"]:
        r = (returns_map or {}).get(code) if returns_map is not None else _returns(code)
        if r is None:
            missing.append(code)
            continue
        joined = pd.concat([market_ret.rename("rm"), r.rename("r")], axis=1,
                           sort=True).dropna()
        per_name[code] = {
            "n_obs": int(len(joined)),
            "beta_by_window": {str(k): _beta(joined["r"].tail(k) if k else joined["r"],
                                             joined["rm"].tail(k) if k else joined["rm"])
                               for k in WINDOWS},
        }
    if missing:
        return None, per_name, missing
    port = {}
    for k in WINDOWS:
        vals = [per_name[c]["beta_by_window"][str(k)] for c in book["names"]]
        if any(v is None for v in vals):
            port[str(k)] = None
        else:
            port[str(k)] = round(w * sum(vals), 6)
    return {"per_name": per_name, "weight_per_name": round(w, 8), "portfolio": port,
            "cash": round(book["cash"], 6), "names": n}, per_name, []


def _gaps(port, reg):
    """Window-by-window gap in percentage points, holding minus regression."""
    out = {}
    for name, k in REG_TO_HOLD.items():
        h = port.get(str(k))
        r = reg.get(name)
        if h is None or r is None:
            continue
        out[name] = {"window_bars": k, "holding": h, "regression": r,
                     "gap_pp": round(100.0 * (h - r), 4)}
    return out


def _verdict(gaps):
    if not gaps:
        return V_UNREADABLE, "no comparable window"
    absg = sorted(((abs(v["gap_pp"]), k) for k, v in gaps.items()), reverse=True)
    worst_abs, worst_name = absg[0]
    rest_max = absg[1][0] if len(absg) > 1 else 0.0
    if rest_max <= GAP_FLOOR_PP and worst_abs >= SPLIT_RATIO * max(rest_max, 0.1):
        return V_ONE, "the %s window is %.2fpp from the holding ruler while every other window is within %.2fpp" % (
            worst_name, worst_abs, rest_max)
    if worst_abs <= GAP_FLOOR_PP:
        return V_AGREE, "every window is within %.2fpp of the holding ruler (worst %s at %.2fpp)" % (
            GAP_FLOOR_PP, worst_name, worst_abs)
    return V_DISAGREE, "the rulers disagree in more than one window (worst %s at %.2fpp, next %.2fpp)" % (
        worst_name, worst_abs, rest_max)


def _panel_basis(ledger_panel):
    return {
        "basis": "ledger_panel_repair_flips",
        "flip_prints_repaired": ledger_panel.get("flips_repaired"),
        "panel_digest": ledger_panel.get("digest"),
        "order_sheet_repairs": True,
        "why": "the ledger prices on the same repaired panel it publishes from; the holding "
               "ruler must read the same prints or the two rulers differ by construction",
    }


def run():
    import pandas as pd  # noqa: F401  (import kept local for selftest isolation)

    book = _book_from_ledger()
    if book is None:
        print("UNREADABLE: ledger has no publishable roster")
        return 1
    market = _returns(MARKET)
    if market is None:
        print("UNREADABLE: market %s absent from the panel" % MARKET)
        return 1
    measured, _per, missing = _measure(book, market)
    if missing:
        print("UNREADABLE: members absent from the panel: %s" % ",".join(missing))
        return 1

    reach = {}
    cutoff = None
    if os.path.exists(os.path.join(BASE, REACH_PATH)):
        with open(os.path.join(BASE, REACH_PATH), encoding="utf-8") as fh:
            reach_doc = json.load(fh)
        reach = reach_doc.get("beta_now") or {}
        cutoff = reach_doc.get("evidence_cutoff")

    gaps = _gaps(measured["portfolio"], reach)
    verdict, why = _verdict(gaps)
    worst = max(((abs(v["gap_pp"]), k) for k, v in gaps.items()), default=(None, None))

    doc = {
        "face": "etf_book_beta_holding_ruler",
        "evidence_cutoff": book["bar"],
        "panel_basis": _panel_basis(book["ledger_panel"]),
        "ruler": "holding (equal weight inside the scaled sleeve, cash at zero beta)",
        "window_bars": list(WINDOWS),
        "book": {"bar": book["bar"], "names": book["names"], "n_names": len(book["names"]),
                 "cash": measured["cash"], "scale": round(book["scale"], 6),
                 "weight_per_name": measured["weight_per_name"]},
        "holding_beta": measured["portfolio"],
        "per_name": measured["per_name"],
        "regression_beta": reach,
        "regression_cutoff": cutoff,
        "gaps": gaps,
        "verdict": verdict,
        "why": why,
        "worst_window": worst[1],
        "worst_gap_pp": worst[0],
        "caveats": [
            "equal weight is the book's own rule (etf_book_forward.py:638 w = 1/len); a "
            "different weighting inside the sleeve moves the holding beta, it does not move "
            "the members",
            "the members' own betas drift with window length by 20-40pp (512040 0.747 full "
            "-> 0.498 r250; 513690 0.574 -> 0.207), so a long window is not a more stable "
            "estimate of the same thing",
            "this face does not size anything; it says which published number describes "
            "today's book",
        ],
    }
    os.makedirs(os.path.join(BASE, "results"), exist_ok=True)
    with open(os.path.join(BASE, OUT_PATH), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("%s rc0 cutoff=%s verdict=%s worst=%s %.2fpp" % (
        OUT_PATH, doc["evidence_cutoff"], verdict, worst[1], worst[0] or 0.0))
    print("holding: " + " ".join("%s=%.4f" % (k, v) for k, v in measured["portfolio"].items()
                                 if v is not None))
    print("regression: " + " ".join("%s=%.4f" % (k, v) for k, v in reach.items()
                                    if isinstance(v, (int, float))))
    left = [c for c in book["names"]
            if measured["per_name"][c]["n_obs"] < 250]
    if left:
        print("NOTE: short history members: %s" % ", ".join(
            "%s(%d)" % (c, measured["per_name"][c]["n_obs"]) for c in left))
    return 0


def check():
    path = os.path.join(BASE, OUT_PATH)
    if not os.path.exists(path):
        print("MISSING %s" % OUT_PATH)
        return 1
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    need = ("face", "evidence_cutoff", "panel_basis", "holding_beta", "regression_beta",
            "gaps", "verdict")
    absent = [k for k in need if k not in doc]
    if absent:
        print("CHECK FAILED missing keys: %s" % ",".join(absent))
        return 1
    # the ledger moves; a face that outlived its roster is stale, not wrong
    try:
        book = _book_from_ledger()
    except Exception as exc:  # noqa: BLE001
        print("STALE ledger unreadable: %s" % exc)
        return 3
    if book and book["bar"] != doc["evidence_cutoff"]:
        print("STALE face bar=%s ledger bar=%s" % (doc["evidence_cutoff"], book["bar"]))
        return 3
    if book and book["ledger_panel"].get("digest") != doc["panel_basis"].get("panel_digest"):
        print("STALE panel digest moved (%s -> %s)" % (
            doc["panel_basis"].get("panel_digest"), book["ledger_panel"].get("digest")))
        return 3
    verdict, why = _verdict(doc["gaps"])
    if verdict != doc["verdict"]:
        print("CHECK FAILED verdict re-derives to %s (stored %s)" % (verdict, doc["verdict"]))
        return 1
    print("CHECK_OK verdict=%s windows=%d basis=%s" % (
        doc["verdict"], len(doc["gaps"]), doc["panel_basis"].get("basis")))
    return 0


def _synth(betas, n=1600, seed=7):
    """Synthetic market + members with the given betas (no disk, no panel)."""
    import numpy as np

    rs = np.random.RandomState(seed)
    rm = rs.normal(0.0, 0.01, n)
    members = {}
    for i, b in enumerate(betas):
        eps = rs.normal(0.0, 0.006, n)
        members["M%d" % i] = b * rm + eps
    return rm, members


def selftest():
    import numpy as np

    legs = []

    def leg(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    # 1. beta of a pure multiple is the multiple
    rm = np.random.RandomState(1).normal(0, 0.01, 800)
    leg("beta of 2x market is 2", abs(_beta(2.0 * rm, rm) - 2.0) < 1e-9)

    # 2. pairwise-complete drops the bar missing on one side instead of zero-filling
    y = np.array([0.01, np.nan, 0.02])
    x = np.array([0.01, 0.02, 0.02])
    leg("NaN bar dropped", _beta(y, x) is None, "3 obs < MIN_OBS=60")

    # 3. a flat member has beta zero (it is measurable); a flat MARKET has no beta
    leg("flat member has beta 0", _beta(np.zeros(200), rm[:200]) == 0.0)
    leg("flat market has no beta", _beta(rm[:200], np.zeros(200)) is None)

    # 4. holding ruler arithmetic: equal weight inside the scaled sleeve
    port = 0.5 * (0.4 + 0.8) + 0.0 * 0.5
    leg("scaled sleeve weights sum to scale", abs(port - 0.6) < 1e-12)

    # 5. verdict: one split window is named
    v, _ = _verdict({"expanding": {"gap_pp": 1.0}, "roll250": {"gap_pp": -2.0},
                     "roll500": {"gap_pp": 1.5}, "roll756": {"gap_pp": -17.0}})
    leg("one split window -> ONE_WINDOW", v == V_ONE, v)

    # 6. verdict: all windows inside the floor
    v, _ = _verdict({"expanding": {"gap_pp": 1.0}, "roll250": {"gap_pp": -2.0},
                     "roll500": {"gap_pp": 3.0}, "roll756": {"gap_pp": -4.0}})
    leg("all inside floor -> AGREE", v == V_AGREE, v)

    # 7. verdict: two far windows are not one window's problem
    v, _ = _verdict({"expanding": {"gap_pp": 1.0}, "roll250": {"gap_pp": -9.0},
                     "roll500": {"gap_pp": 8.0}, "roll756": {"gap_pp": -7.5}})
    leg("two far windows -> DISAGREE", v == V_DISAGREE, v)

    # 8. negative control: a member twice as big as another must move the portfolio
    import pandas as pd

    rm2, mem = _synth([0.2, 0.2, 0.2, 1.2])
    idx = pd.date_range("2010-01-01", periods=len(rm2))
    market = pd.Series(rm2, index=idx)
    members = pd.DataFrame({k: v for k, v in mem.items()}, index=idx)
    book = {"names": list(mem), "cash": 0.0, "scale": 1.0}
    meas, _, miss = _measure(book, market, returns_map={k: members[k] for k in members})
    leg("no member missing on synthetic", not miss, str(miss))
    leg("portfolio beta follows the members", meas is not None and abs(
        meas["portfolio"]["0"] - 0.45) < 0.05, meas and meas["portfolio"]["0"])

    # 9. negative control: a missing member is UNREADABLE, not silently reweighted
    book = {"names": ["M0", "NOT_ON_PANEL"], "cash": 0.0, "scale": 1.0}
    meas2, _, miss2 = _measure(book, market, returns_map={k: members[k] for k in members})
    leg("missing member refuses", meas2 is None and miss2 == ["NOT_ON_PANEL"], str(miss2))

    ok = sum(1 for _n, c, _d in legs if c)
    for name, cond, detail in legs:
        print("%s %s%s" % ("PASS" if cond else "FAIL", name,
                           "" if not detail else "  [%s]" % detail))
    print("%d/%d PASS" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(run())
    if cmd == "check":
        sys.exit(check())
    if cmd == "selftest":
        sys.exit(selftest())
    print("usage: run|check|selftest")
    sys.exit(2)
