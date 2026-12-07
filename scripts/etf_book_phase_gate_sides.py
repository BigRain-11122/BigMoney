"""The third word ("I cannot tell") must be spent only where the phases disagree.

`candidate_year_gate_phases.py` adjudicates a book over five weekly starts and speaks
three words: ADMIT / REFUSE / UNADJUDICABLE_PHASE. Its rule (RULE, frozen before read):

    if len(set(verdicts)) > 1   -> UNADJUDICABLE_PHASE
    elif spread > margin        -> UNADJUDICABLE_PHASE
    else                        -> verdicts[0]

where spread = max-min of the per-phase reading and margin = |median - line|.

The second test is a PROXY for "the sampled phases could have landed on the other side of
the line". It under-fires: for `nobond_vt08_adopted` the five net top-2 shares are
0.7066 / 0.7751 / 0.7914 / 0.7962 / 0.8203 -- every one of them is above the 0.70 line,
the line is nowhere near the observed range (min 0.7066 > 0.70), and yet
spread 11.37pp > margin 9.14pp spends the third word. A book that fails in 5 of 5 phases
is being reported as "cannot tell", so the supply pipeline keeps it alive as an open
question instead of closing it.

The direct test is `line in [min, max]`: if the observed phase range does not contain the
line, no phase read the other side, and the phases agree. That is exactly the `side` field
the caliber adjudicator already publishes ("pass" / "fail" / "mixed") -- so this face does
not invent a new measurement, it re-reads the one on the page and asks whether the state
follows from it.

This face is ADVISORY. The producer's rule is frozen before read; changing it is a
separate decision that needs the evidence collected here. Nothing in this file writes the
producer's receipt, and the producer is not imported (so a stale receipt cannot make this
face agree with it by construction).

Usage:
    python scripts/etf_book_phase_gate_sides.py run
    python scripts/etf_book_phase_gate_sides.py check
    python scripts/etf_book_phase_gate_sides.py selftest
"""
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECEIPT = os.path.join(ROOT, "results", "etf_book_phase_gate.json")
OUT = os.path.join(ROOT, "results", "etf_book_phase_gate_sides.json")

# calibers are published as {name: {line, pass_when, best, worst, median, state, side}};
# we read line/pass_when from there rather than retyping them here.
CALIBER_KEYS = ("net_top2_share", "gross_top2_share", "effective_years", "years_for_half")
TOL = 1e-9


def side_of(values, line, pass_when):
    """Which side of `line` the phases sit on, and how many on each side.

    pass_when is the producer's own vocabulary: "le" = pass when value <= line,
    "ge" = pass when value >= line.
    """
    if pass_when == "le":
        passed = [float(v) <= line + 0.0 for v in values]
    elif pass_when == "ge":
        passed = [float(v) >= line - 0.0 for v in values]
    else:
        raise ValueError("unknown pass_when %r" % (pass_when,))
    n_pass = sum(1 for p in passed if p)
    n_fail = len(passed) - n_pass
    if n_fail == 0:
        side = "pass"
    elif n_pass == 0:
        side = "fail"
    else:
        side = "mixed"
    return side, n_pass, n_fail, passed


def adjudicate(values, line, pass_when):
    """Re-read the third word off the observed phase set.

    corrected_state is one of ADMIT / REFUSE / UNADJUDICABLE_PHASE, and it is
    UNADJUDICABLE_PHASE only when the phases genuinely split.
    """
    values = [float(v) for v in values]
    side, n_pass, n_fail, passed = side_of(values, line, pass_when)
    lo, hi = min(values), max(values)
    med = float(statistics.median(values))
    margin = abs(med - line)
    spread = hi - lo
    line_in_range = (lo - TOL) <= line <= (hi + TOL)
    if side == "pass":
        corrected = "ADMIT"
    elif side == "fail":
        corrected = "REFUSE"
    else:
        corrected = "UNADJUDICABLE_PHASE"
    return {
        "phases": len(values),
        "line": line,
        "pass_when": pass_when,
        "min": lo,
        "max": hi,
        "median": round(med, 6),
        "spread_pp": round(spread * 100.0, 4),
        "margin_pp": round(margin * 100.0, 4),
        "n_pass": n_pass,
        "n_fail": n_fail,
        "side": side,
        "line_in_range": line_in_range,
        "corrected_state": corrected,
        # the producer's proxy fires even when the phases never split
        "proxy_fires": spread > margin,
        "proxy_disagrees_with_side": (spread > margin) and side != "mixed",
    }


def _rel(path):
    """Relative-to-repo when the path lives on the same drive, else the absolute path.

    os.path.relpath raises on a different Windows mount, and a selftest fixture lives in
    %TEMP% (C:) while the repo is on K:.
    """
    try:
        return os.path.relpath(path, ROOT).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


def load_receipt(path=RECEIPT):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def book_sides(book):
    """Re-derive every caliber of one book from its own phase rows."""
    rows = book.get("phase_rows") or []
    ca = book.get("caliber_adjudication") or {}
    out = {"book": book.get("book"), "phase_starts": [r.get("start") for r in rows],
           "verdicts": [r.get("verdict") for r in rows],
           "publisher_state": (book.get("adjudication") or {}).get("state"),
           "calibers": {}, "misreads": []}
    for key in CALIBER_KEYS:
        meta = ca.get(key) or {}
        line = meta.get("line")
        pass_when = meta.get("pass_when")
        if line is None or pass_when is None:
            # not published -> cannot re-derive; say so instead of guessing
            out["calibers"][key] = {"state": "CALIBER_NOT_PUBLISHED"}
            continue
        values = [(r.get("calibers") or {}).get(key) for r in rows]
        if any(v is None for v in values) or not values:
            out["calibers"][key] = {"state": "PHASE_VALUE_MISSING"}
            continue
        adj = adjudicate(values, line, pass_when)
        pub = meta.get("state")
        adj["published_state"] = pub
        # cross-check the re-derived calibers against the published ones (a face that
        # recomputes itself must not silently read a different set of numbers)
        adj["published_best"] = meta.get("best")
        adj["published_worst"] = meta.get("worst")
        adj["published_median"] = meta.get("median")
        adj["best_matches"] = (
            meta.get("best") is None or abs(float(meta["best"]) - adj["min"]) <= 1e-6)
        adj["worst_matches"] = (
            meta.get("worst") is None or abs(float(meta["worst"]) - adj["max"]) <= 1e-6)
        adj["median_matches"] = (
            meta.get("median") is None or abs(float(meta["median"]) - adj["median"]) <= 1e-6)
        if adj["proxy_disagrees_with_side"] and pub == "UNADJUDICABLE_CALIBER":
            out["misreads"].append(
                {"caliber": key, "published_state": pub,
                 "corrected_state": adj["corrected_state"],
                 "n_on_winning_side": (adj["n_pass"] if adj["side"] == "pass"
                                       else adj["n_fail"]),
                 "spread_pp": adj["spread_pp"], "margin_pp": adj["margin_pp"],
                 "line_in_range": adj["line_in_range"]})
        out["calibers"][key] = adj
    return out


def build_payload(path=RECEIPT):
    """Compute the advisory face WITHOUT touching the published file.

    r2576: `check` must never be the hand that makes its own consumer stale -- so the
    arithmetic lives here and only `run()` writes.
    """
    rc = load_receipt(path)
    line = (rc.get("rule") or {}).get("line_top2_share")
    books = [book_sides(b) for b in (rc.get("books") or [])]

    # the book-level third word (top-2 share only) and its correction
    book_level = []
    for b in rc.get("books") or []:
        rows = [r for r in (b.get("phase_rows") or [])
                if r.get("top2_share") is not None]
        adj = b.get("adjudication") or {}
        if not rows or line is None:
            book_level.append({"book": b.get("book"), "state": "NO_PHASE_VALUES"})
            continue
        vals = [r.get("top2_share") for r in rows]
        starts = [r.get("start") for r in rows]
        a = adjudicate(vals, line, "le")
        a["book"] = b.get("book")
        a["published_state"] = adj.get("state")
        a["distinct_verdicts"] = adj.get("distinct_verdicts")
        if a["side"] == "mixed":
            # name the phases on the SMALLER side -- those are the ones that would have
            # to disappear for the gate to speak
            passed = [s for s, v in zip(starts, vals) if float(v) <= line]
            failed = [s for s, v in zip(starts, vals) if float(v) > line]
            a["passing_phases"] = passed
            a["failing_phases"] = failed
            if len(passed) < len(failed):
                a["minority_side"], a["minority_phases"] = "pass", passed
            elif len(failed) < len(passed):
                a["minority_side"], a["minority_phases"] = "fail", failed
            else:
                a["minority_side"], a["minority_phases"] = "tie", sorted(passed + failed)
        book_level.append(a)

    total = sum(len(b["calibers"]) for b in books)
    misreads = [dict(m, book=b["book"]) for b in books for m in b["misreads"]]
    undecidable_pub = [b["book"] for b in book_level
                       if b.get("published_state") == "UNADJUDICABLE_PHASE"]
    undecidable_corr = [b["book"] for b in book_level
                        if b.get("corrected_state") == "UNADJUDICABLE_PHASE"]
    split_books = [b for b in book_level if b.get("side") == "mixed"]

    payload = {
        "face": "etf_book_phase_gate_sides",
        "question": ("does the phase gate spend its third word only where the phases "
                     "actually disagree, and if not, how many readings does it mislabel?"),
        "source_receipt": _rel(path),
        "source_asof": rc.get("asof"),
        "data_cutoff": (rc.get("data") or {}).get("last_bar"),
        "rule_under_test": (rc.get("rule") or {}).get("aggregate"),
        "reading": {
            "books": len(book_level),
            "caliber_rows": total,
            "published_undecidable_books": undecidable_pub,
            "corrected_undecidable_books": undecidable_corr,
            "books_whose_third_word_was_wrong": [
                b["book"] for b in book_level
                if b.get("published_state") == "UNADJUDICABLE_PHASE"
                and b.get("corrected_state") != "UNADJUDICABLE_PHASE"],
            "caliber_misreads": len(misreads),
            "split_books": [b for b in split_books],
        },
        "book_level": book_level,
        "books": books,
        "misreads": misreads,
        "advisory": ("ADVISORY ONLY: the producer's RULE is frozen before read. This face "
                     "re-reads the published per-phase numbers and reports where the "
                     "spread>margin proxy spends the third word on a unanimous phase set; "
                     "it does not change any verdict."),
    }
    return payload


def run(path=RECEIPT, out_path=OUT):
    """Publish the advisory face. The only function in this file that writes."""
    payload = build_payload(path=path)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return payload


def check(path=RECEIPT, out_path=OUT):
    """Re-derive the published advisory face and report STALE / problems."""
    problems = []
    try:
        with open(out_path, "r", encoding="utf-8") as fh:
            published = json.load(fh)
    except FileNotFoundError:
        print("STALE: %s is absent -- run `run` first" % os.path.relpath(out_path, ROOT))
        return 1
    fresh = build_payload(path=path)
    if published.get("source_asof") != fresh.get("source_asof"):
        problems.append("source_asof moved: %r -> %r"
                        % (published.get("source_asof"), fresh.get("source_asof")))
    pr = published.get("reading") or {}
    fr = fresh.get("reading") or {}
    for key in ("books", "caliber_rows", "caliber_misreads"):
        if pr.get(key) != fr.get(key):
            problems.append("%s: %r -> %r" % (key, pr.get(key), fr.get(key)))
    if pr.get("corrected_undecidable_books") != fr.get("corrected_undecidable_books"):
        problems.append("corrected_undecidable_books drifted")
    for b in fresh.get("books") or []:
        for key, adj in (b.get("calibers") or {}).items():
            for flag in ("best_matches", "worst_matches", "median_matches"):
                if adj.get(flag) is False:
                    problems.append("%s/%s: re-derived value disagrees with published (%s)"
                                    % (b.get("book"), key, flag))
    if problems:
        print("CHECK FAILED (%d)" % len(problems))
        for p in problems:
            print("  -", p)
        return 1
    print("check OK: %d books / %d caliber rows / %d misread(s)"
          % (fr["books"], fr["caliber_rows"], fr["caliber_misreads"]))
    return 0


# ---------------------------------------------------------------- selftest

def _legs():
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, ""))
        except AssertionError as exc:
            legs.append((name, False, str(exc) or "assertion failed"))
        except Exception as exc:  # noqa: BLE001 - a leg that raises is a red leg
            legs.append((name, False, "%s: %s" % (type(exc).__name__, exc)))

    # L1 the case that motivated this face: unanimous fail, spread > margin
    def l1():
        v = [0.706647, 0.775128, 0.791354, 0.796201, 0.820325]
        a = adjudicate(v, 0.70, "le")
        assert a["side"] == "fail", a["side"]
        assert a["proxy_fires"] is True, "spread must exceed margin here"
        assert a["line_in_range"] is False, "line is outside [0.7066, 0.8203]"
        assert a["corrected_state"] == "REFUSE", a["corrected_state"]
        assert a["proxy_disagrees_with_side"] is True
    leg("L1 unanimous fail with spread>margin is REFUSE, not 'cannot tell'", l1)

    # L2 the counter-case: phases genuinely split -> third word is earned
    def l2():
        v = [0.667815, 0.7001, 0.846714, 0.8543, 0.875843]
        a = adjudicate(v, 0.70, "le")
        assert a["side"] == "mixed", a["side"]
        assert a["line_in_range"] is True
        assert a["corrected_state"] == "UNADJUDICABLE_PHASE"
    leg("L2 a split phase set keeps the third word", l2)

    # L3 unanimous pass with a wide spread is ADMIT
    def l3():
        v = [0.40, 0.45, 0.50, 0.55, 0.60]
        a = adjudicate(v, 0.70, "le")
        assert a["side"] == "pass"
        assert a["corrected_state"] == "ADMIT"
        assert a["proxy_fires"] is False, "spread 20pp < margin 20pp? median .5 -> 20pp"
    leg("L3 unanimous pass with wide spread stays ADMIT", l3)

    # L4 the "ge" direction (effective years / years for half)
    def l4():
        v = [4.026723, 4.208001, 4.588988, 5.110292, 5.780246]
        a = adjudicate(v, 3.0, "ge")
        assert a["side"] == "pass", a["side"]
        assert a["corrected_state"] == "ADMIT"
        assert a["proxy_fires"] is True, "spread 1.75 > margin 1.75 (median 4.75)"
        assert a["proxy_disagrees_with_side"] is True
    leg("L4 a 'ge' caliber with spread>margin but all passing is ADMIT", l4)

    # L5 'ge' failing everywhere is REFUSE
    def l5():
        v = [1.0, 1.0, 1.5, 2.0, 2.0]
        a = adjudicate(v, 3.0, "ge")
        assert a["side"] == "fail"
        assert a["corrected_state"] == "REFUSE"
    leg("L5 a 'ge' caliber failing in every phase is REFUSE", l5)

    # L6 an unknown direction must not be guessed
    def l6():
        try:
            side_of([1.0], 0.5, "between")
        except ValueError:
            return
        raise AssertionError("unknown pass_when must raise, not default")
    leg("L6 unknown pass_when raises instead of defaulting", l6)

    # L7 a single phase has zero spread and is decidable by its own side
    def l7():
        a = adjudicate([0.65], 0.70, "le")
        assert a["spread_pp"] == 0.0
        assert a["corrected_state"] == "ADMIT"
    leg("L7 one phase is decidable by its own side", l7)

    # L8 the exact-line phase counts as pass (le) and is not 'mixed'
    def l8():
        a = adjudicate([0.70, 0.70, 0.70], 0.70, "le")
        assert a["side"] == "pass", a["side"]
        assert a["corrected_state"] == "ADMIT"
    leg("L8 reading exactly the line is a pass, not a split", l8)

    # L9 the face must not import the producer (a stale receipt cannot make it agree)
    def l9():
        # ask the interpreter, not the source text: the source contains this very
        # assertion, so a substring test would fail on its own wording
        assert "candidate_year_gate_phases" not in sys.modules, \
            "producer module must not be loaded by this face"
    leg("L9 the advisory face does not import the producer", l9)

    # L10 book_sides re-derives from phase rows and cross-checks published best/worst
    def l10():
        book = {
            "book": "toy",
            "phase_rows": [
                {"start": "2020-01-01", "verdict": "CONDITIONAL",
                 "calibers": {"net_top2_share": 0.71, "gross_top2_share": 0.60,
                              "effective_years": 4.0, "years_for_half": 1.0}},
                {"start": "2020-01-08", "verdict": "CONDITIONAL",
                 "calibers": {"net_top2_share": 0.83, "gross_top2_share": 0.65,
                              "effective_years": 5.0, "years_for_half": 2.0}},
            ],
            "caliber_adjudication": {
                "net_top2_share": {"line": 0.7, "pass_when": "le", "state": "UNADJUDICABLE_CALIBER",
                                   "best": 0.71, "worst": 0.83, "median": 0.77},
                "gross_top2_share": {"line": 0.7, "pass_when": "le", "state": "PASS",
                                     "best": 0.60, "worst": 0.65, "median": 0.625},
                "effective_years": {"line": 3.0, "pass_when": "ge", "state": "PASS",
                                    "best": 4.0, "worst": 5.0, "median": 4.5},
                "years_for_half": {"line": 3, "pass_when": "ge", "state": "FAIL",
                                   "best": 1.0, "worst": 2.0, "median": 1.5},
            },
        }
        s = book_sides(book)
        assert s["calibers"]["net_top2_share"]["corrected_state"] == "REFUSE"
        assert s["calibers"]["gross_top2_share"]["corrected_state"] == "ADMIT"
        assert s["calibers"]["effective_years"]["corrected_state"] == "ADMIT"
        assert s["calibers"]["years_for_half"]["corrected_state"] == "REFUSE"
        assert s["calibers"]["net_top2_share"]["best_matches"] is True
        assert s["calibers"]["net_top2_share"]["worst_matches"] is True
        assert [m["caliber"] for m in s["misreads"]] == ["net_top2_share"], s["misreads"]
    leg("L10 book_sides re-derives all four calibers and flags only the misread", l10)

    # L11 a published best/worst that disagrees is caught, not silently accepted
    def l11():
        book = {
            "book": "drift",
            "phase_rows": [
                {"start": "a", "calibers": {"net_top2_share": 0.71}},
                {"start": "b", "calibers": {"net_top2_share": 0.83}},
            ],
            "caliber_adjudication": {
                "net_top2_share": {"line": 0.7, "pass_when": "le",
                                   "state": "UNADJUDICABLE_CALIBER",
                                   "best": 0.60, "worst": 0.83, "median": 0.77},
            },
        }
        s = book_sides(book)
        assert s["calibers"]["net_top2_share"]["best_matches"] is False
    leg("L11 a published best that disagrees with the rows is flagged", l11)

    # L12 an absent caliber is named, not guessed
    def l12():
        s = book_sides({"book": "x", "phase_rows": [{"start": "a", "calibers": {}}],
                        "caliber_adjudication": {}})
        assert s["calibers"]["net_top2_share"]["state"] == "CALIBER_NOT_PUBLISHED"
    leg("L12 an unpublished caliber is named, not guessed", l12)

    # L13 the named minority is the SMALLER side, not whichever side the loop hit first
    def l13():
        receipt = {
            "rule": {"line_top2_share": 0.70},
            "books": [{
                "book": "one_admit_four_fail",
                "phase_rows": [
                    {"start": "2020-01-01", "verdict": "CONDITIONAL", "top2_share": 0.7001},
                    {"start": "2020-01-08", "verdict": "ADMIT", "top2_share": 0.6678},
                    {"start": "2020-01-15", "verdict": "REFUSE", "top2_share": 0.8467},
                    {"start": "2020-01-22", "verdict": "CONDITIONAL", "top2_share": 0.8758},
                    {"start": "2020-01-29", "verdict": "CONDITIONAL", "top2_share": 0.8543},
                ],
                "adjudication": {"state": "UNADJUDICABLE_PHASE",
                                 "distinct_verdicts": ["ADMIT", "CONDITIONAL", "REFUSE"]},
            }],
        }
        import tempfile
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        try:
            json.dump(receipt, tmp)
            tmp.close()
            p = run(path=tmp.name, out_path=tmp.name + ".out.json")
        finally:
            os.unlink(tmp.name)
            if os.path.exists(tmp.name + ".out.json"):
                os.unlink(tmp.name + ".out.json")
        b = p["book_level"][0]
        assert b["side"] == "mixed", b["side"]
        assert b["n_pass"] == 1 and b["n_fail"] == 4, (b["n_pass"], b["n_fail"])
        assert b["minority_side"] == "pass", b["minority_side"]
        assert b["minority_phases"] == ["2020-01-08"], b["minority_phases"]
        assert b["corrected_state"] == "UNADJUDICABLE_PHASE"
    leg("L13 the minority is the smaller side, named by phase start", l13)

    # L14 `check` must not write the published face -- a check that mutates its own
    # input is the hand that makes every consumer stale (r2576 live fire on
    # supply_candidate_face.py, r2445 family)
    def l14():
        if not os.path.exists(OUT) or not os.path.exists(RECEIPT):
            return  # nothing published yet in a clean checkout: not a red, not a green
        before = open(OUT, "rb").read()
        check(path=RECEIPT, out_path=OUT)
        after = open(OUT, "rb").read()
        assert before == after, "check() rewrote %s -- it must be read-only" % _rel(OUT)
    leg("L14 check is read-only (never rewrites its own input)", l14)

    # L15 build_payload is pure: two calls give the same bytes, and neither writes
    def l15():
        if not os.path.exists(RECEIPT):
            return
        before = open(OUT, "rb").read() if os.path.exists(OUT) else None
        a = json.dumps(build_payload(path=RECEIPT), sort_keys=True, ensure_ascii=False)
        b = json.dumps(build_payload(path=RECEIPT), sort_keys=True, ensure_ascii=False)
        assert a == b, "build_payload is not deterministic"
        after = open(OUT, "rb").read() if os.path.exists(OUT) else None
        assert before == after, "build_payload wrote the face"
    leg("L15 build_payload is deterministic and writes nothing", l15)

    return legs


def selftest():
    legs = _legs()
    failed = [l for l in legs if not l[1]]
    for name, ok, msg in legs:
        print("%s %s%s" % ("PASS" if ok else "FAIL", name, (" -- " + msg) if msg else ""))
    print("\n%d/%d legs passed" % (len(legs) - len(failed), len(legs)))
    return 0 if not failed else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        p = run()
        r = p["reading"]
        print("books=%d caliber_rows=%d misreads=%d"
              % (r["books"], r["caliber_rows"], r["caliber_misreads"]))
        print("published undecidable: %s" % (", ".join(r["published_undecidable_books"]) or "-"))
        print("third word was wrong on: %s"
              % (", ".join(r["books_whose_third_word_was_wrong"]) or "-"))
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
