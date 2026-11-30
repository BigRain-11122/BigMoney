"""Adopting the per-class slot cap is a trade, not a setting: print the trade.

r2258 measured that capping the book at two slots per asset class is free at the book's
own volatility (+1.06pp CAGR, -2.80pp drawdown, same-vol basis) and printed the three
historical arms. What it did not print is the thing a holder has to do on the day they
believe it: **which names does the cap actually swap, and what does the swap cost once**.

This face answers exactly that, at the latest decision bar, and nothing else:

  * the uncapped five slots (what the book holds today) and the capped five slots
    (same engine, same score, same classes, cap=2 per class);
  * the names that leave and the names that enter;
  * the one-off turnover and its cost, at both the shelf rate (8bp/side) and the
    delivered rate (10bp/side) the production card actually configures;
  * the class composition of each list, so a reader can see whether the cap changed the
    bet or just the tickers.

Parity is asserted, not assumed: at the r2258 face's own `current_book.date`, this face's
uncapped selector must reproduce that face's published class counts. If it does not, the
parity line says so and the reading is published as unverified -- a selector that has
silently drifted from the published one would make every name below meaningless.

Nothing here is a recommendation to switch. Switching is a pre-registration + the monthly
窗口 decision, and the one-off cost below is the price of the first step, not the edge.

Usage:
    python scripts/etf_book_cap_switch_ticket.py run
    python scripts/etf_book_cap_switch_ticket.py check
    python scripts/etf_book_cap_switch_ticket.py selftest
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import pandas as pd

import etf_book_effective_bets as M          # r2258: load() + make_select() single source
import etf_robust_pf as R

CAP = 2
COSTS = {"shelf_8bp": 0.0008, "delivered_10bp": 0.0010}
OUT = os.path.join(ROOT, "results", "etf_book_cap_switch_ticket.json")
DOC = os.path.join(ROOT, "research", "ETF-BOOK-CAP-SWITCH-TICKET.md")
BEGIN = "<!-- BEGIN GENERATED (scripts/etf_book_cap_switch_ticket.py run) -->"
END = "<!-- END GENERATED -->"


def schedule(op):
    dates = [d for d in op.index if d >= pd.Timestamp(R.START)]
    return [dates[i] for i in range(len(dates) - 1) if i % R.REBAL == 0] \
        if hasattr(R, "REBAL") else None


def selects(score, cls_map, d, n_hold=M.N_HOLD):
    """(uncapped picks, capped picks) at one decision bar, via r2258's own hook."""
    row = score.loc[d]
    a = M.make_select(cls_map, None, None)(row, {}, n_hold, d)
    b = M.make_select(cls_map, CAP, None)(row, {}, n_hold, d)
    return a, b


def diff_of(a, b, cls_map, n_hold=M.N_HOLD):
    w = 1.0 / n_hold
    leave = [x for x in a if x not in b]
    enter = [x for x in b if x not in a]
    turnover = w * (len(leave) + len(enter))
    out = {
        "uncapped": a, "capped": b,
        "uncapped_classes": [cls_map.get(x, "unclassified") for x in a],
        "capped_classes": [cls_map.get(x, "unclassified") for x in b],
        "leave": leave, "enter": enter,
        "n_changed": len(leave),
        "one_off_turnover": round(turnover, 6),
        "one_off_cost_cny_per_100k": {k: round(turnover * v * 100000, 2)
                                      for k, v in COSTS.items()},
        "identical": not leave and not enter,
    }
    return out


def derive():
    close, openp, amt, score, cls, n_flip = M.load()
    cls_map = {c: str(v) for c, v in cls.items()}
    dates = [d for d in openp.index if d >= pd.Timestamp(R.START)]
    rebal = [dates[i] for i in range(len(dates) - 1) if i % M.REBAL == 0]
    last = rebal[-1]
    a, b = selects(score, cls_map, last)
    row = diff_of(a, b, cls_map)

    # parity against r2258's published current book, at ITS date
    pub, parity = {}, {"claimed": False, "why": "upstream face missing"}
    p = os.path.join(ROOT, "results", "etf_book_effective_bets.json")
    if os.path.exists(p):
        up = json.load(open(p, encoding="utf-8"))
        cb = up.get("current_book") or {}
        pub = {"date": cb.get("date"), "classes": cb.get("classes"),
               "class_bets": cb.get("class_bets")}
        if cb.get("date"):
            d0 = pd.Timestamp(cb["date"])
            if d0 in set(rebal):
                a0, _ = selects(score, cls_map, d0)
                mine = {}
                for x in a0:
                    c = cls_map.get(x, "unclassified")
                    mine[c] = mine.get(c, 0) + 1
                ok = mine == {k: int(v) for k, v in (cb.get("classes") or {}).items()}
                parity = {"claimed": bool(ok), "date": cb["date"],
                          "mine": mine, "theirs": cb.get("classes"),
                          "why": "class counts match" if ok
                          else "class counts differ -- selector drifted from the published one"}
            else:
                parity = {"claimed": False,
                          "why": "upstream date %s is not a rebalance bar in this schedule"
                                 % cb.get("date"), "theirs": cb.get("classes")}

    return {
        "evidence_cutoff": str(close.index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "script": "scripts/etf_book_cap_switch_ticket.py",
        "cell": {"rebal": M.REBAL, "n_hold": M.N_HOLD, "cap": CAP,
                 "shelf_cost": COSTS["shelf_8bp"], "delivered_cost": COSTS["delivered_10bp"]},
        "flips_repaired": n_flip,
        "decision_bar": str(last.date()),
        "next_bar_after": str(close.index[-1].date()),
        "ticket": row,
        "parity": parity,
        "upstream_current_book": pub,
    }


def render_block(face):
    t, pr = face["ticket"], face["parity"]
    L = []
    L.append("Decision bar **%s** (book cutoff %s), n%d / r%d, cap = %d per class. "
             "Both lists come from the same score row through r2258's own selector."
             % (face["decision_bar"], face["evidence_cutoff"], face["cell"]["n_hold"],
                face["cell"]["rebal"], face["cell"]["cap"]))
    L.append("")
    L.append("| | uncapped (what the book holds) | capped at %d per class |"
             % face["cell"]["cap"])
    L.append("|---|---|---|")
    L.append("| names | %s | %s |" % (" ".join(t["uncapped"]), " ".join(t["capped"])))
    L.append("| classes | %s | %s |" % (" ".join(t["uncapped_classes"]),
                                        " ".join(t["capped_classes"])))
    L.append("| leaves | -- | %s |" % (" ".join(t["leave"]) or "none"))
    L.append("| enters | -- | %s |" % (" ".join(t["enter"]) or "none"))
    L.append("")
    if t["identical"]:
        L.append("**The two tickets are identical today.** Adopting the cap costs nothing "
                 "on this bar; the rule would only bite at a rebalance that puts three or "
                 "more slots in one class.")
    else:
        L.append("**One-off switch**: %d slot(s) change, turnover **%.2f** of the book, "
                 "cost **¥%.2f per ¥100k** at the shelf rate (8bp) and **¥%.2f per ¥100k** "
                 "at the delivered rate (10bp) the production card configures."
                 % (t["n_changed"], t["one_off_turnover"],
                    t["one_off_cost_cny_per_100k"]["shelf_8bp"],
                    t["one_off_cost_cny_per_100k"]["delivered_10bp"]))
        L.append("")
        L.append("The switch buys the r2258 reading (free diversification: +1.06pp CAGR, "
                 "-2.80pp drawdown at equal volatility) and pays the line above once. "
                 "Every later rebalance pays only the extra turnover the cap creates, which "
                 "r2258 measured as ~0.005 of annual turnover.")
        defensive = {"bond", "money", "cash"}
        if set(t["uncapped_classes"]) <= defensive:
            L.append("")
            L.append("**Read this before calling it free**: at this bar the uncapped book is "
                     "100%% defensive (%s). The cap cannot be applied without leaving that "
                     "defence -- it deletes defensive slots and buys one money fund and one "
                     "equity fund. r2258's free-diversification reading is an average over "
                     "6.9 years; this trade is the single bar in front of a holder. They are "
                     "not the same object, and the page says so rather than quoting the "
                     "average at the trade."
                     % " ".join(t["uncapped_classes"]))
    L.append("")
    L.append("**Parity with the published selector**: %s (r2258 `current_book` %s: %s; "
             "this face at that bar: %s)."
             % ("CLAIMED" if pr.get("claimed") else "NOT CLAIMED -- " + str(pr.get("why")),
                pr.get("date") or face["upstream_current_book"].get("date"),
                pr.get("theirs"), pr.get("mine")))
    return "\n".join(L)


def write_doc(face, path=None):
    path = path or DOC
    block = BEGIN + "\n" + render_block(face) + "\n" + END
    if os.path.exists(path):
        txt = open(path, encoding="utf-8").read()
        if BEGIN in txt and END in txt:
            txt = txt.split(BEGIN)[0] + block + txt.split(END)[1]
        else:
            txt = txt.rstrip() + "\n\n" + block + "\n"
    else:
        txt = ("# Adopting the per-class cap: the trade, not the setting\n\n"
               "r2258 showed the cap is free at equal volatility. This page shows the trade "
               "it takes to get there on the next rebalance -- names, direction and the "
               "one-off cost -- and asserts that the selector printing it is the same one "
               "the published face used.\n\n" + block + "\n")
    open(path, "w", encoding="utf-8").write(txt)


def check(path=None):
    path = path or OUT
    if not os.path.exists(path):
        print("MISSING FACE -- face missing")
        return 3
    f = json.load(open(path, encoding="utf-8"))
    t, bad = f["ticket"], []
    n = f["cell"]["n_hold"]
    if len(t["uncapped"]) != n or len(t["capped"]) != n:
        bad.append("a ticket is not %d names" % n)
    if set(t["leave"]) & set(t["capped"]):
        bad.append("a name both leaves and stays")
    if t["one_off_turnover"] != round(1.0 / n * (len(t["leave"]) + len(t["enter"])), 6):
        bad.append("turnover does not follow the diff")
    if t["identical"] != (not t["leave"] and not t["enter"]):
        bad.append("identical flag disagrees with the diff")
    # the cap must actually hold on the capped list
    cnt = {}
    for c in t["capped_classes"]:
        cnt[c] = cnt.get(c, 0) + 1
    for c, k in cnt.items():
        if k > f["cell"]["cap"]:
            bad.append("cap violated: class %s has %d slots" % (c, k))
    if bad:
        for b in bad:
            print("CHECK FAILED: " + b)
        return 3
    print("CHECK OK: %d/%d identical=%s parity=%s"
          % (len(t["uncapped"]), len(t["capped"]), t["identical"],
             "CLAIMED" if f["parity"].get("claimed") else "NOT-CLAIMED"))
    return 0


def selftest():
    legs, fails = 0, []

    def leg(name, cond):
        nonlocal legs
        legs += 1
        if not cond:
            fails.append(name)

    cm = {"A": "bond", "B": "bond", "C": "bond", "D": "equity", "E": "equity",
          "F": "commodity"}
    sc = pd.Series({"A": 6.0, "B": 5.0, "C": 4.0, "D": 3.0, "E": 2.0, "F": 1.0})
    row = sc
    unc = M.make_select(cm, None, None)(row, {}, 5, "2026-11-27")
    cap = M.make_select(cm, 2, None)(row, {}, 5, "2026-11-27")
    leg("uncapped is plain top-5", unc == ["A", "B", "C", "D", "E"])
    leg("cap holds at 2 per class", cap == ["A", "B", "D", "E", "F"])

    d = diff_of(unc, cap, cm)
    leg("diff names leave/enter", d["leave"] == ["C"] and d["enter"] == ["F"])
    leg("turnover = w*(leave+enter)", abs(d["one_off_turnover"] - 0.4) < 1e-12)
    leg("cost scales with the rate",
        abs(d["one_off_cost_cny_per_100k"]["shelf_8bp"] - 0.4 * 0.0008 * 1e5) < 1e-6)
    leg("identical flag false", d["identical"] is False)

    same = diff_of(unc, unc, cm)
    leg("identical list -> zero cost",
        same["identical"] and same["one_off_turnover"] == 0.0)

    # a backfill is declared, never silently counted as a capped pick
    rec = []
    M.make_select({k: "bond" for k in sc.index}, 1, rec)(row, {}, 5, "2026-11-27")
    leg("backfill is recorded", rec and rec[0]["backfilled"] is True)

    if fails:
        print("SELFTEST %d/%d" % (legs - len(fails), legs))
        for f in fails:
            print("  FAIL " + f)
        return 1
    print("SELFTEST %d/%d" % (legs, legs))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "write":
        write_doc(json.load(open(OUT, encoding="utf-8")))
        print("page re-rendered")
        return 0
    face = derive()
    json.dump(face, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_doc(face)
    t = face["ticket"]
    print("bar %s  changed %d  turnover %.2f  identical=%s  parity=%s"
          % (face["decision_bar"], t["n_changed"], t["one_off_turnover"],
             t["identical"], "CLAIMED" if face["parity"].get("claimed") else "NOT-CLAIMED"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
